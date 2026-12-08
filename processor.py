from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pdfplumber
import pikepdf
from pdfplumber.utils import extract_text


# Extend this dictionary only with abbreviations confirmed by the PDF legend.
ABBREVIATIONS = {
    "AK": "Answer Key",
    "AR": "Answer Key",  # Retained as an alias for PDFs that use AR.
    "LP": "Lesson Planner",
    "OLP": "Online Practice",
    "SB": "Student's Book",
    "TR": "Teacher's Resources",
    "WB": "Workbook",
    "WS": "Worksheet",
}


class TaggingError(Exception):
    """Raised when a PDF cannot be modified safely."""


def obj_key(obj: Any) -> tuple:
    try:
        return ("indirect", *obj.objgen)
    except Exception:
        return ("direct", id(obj))


def pdf_string(value: Any) -> str:
    if value is None:
        return ""
    try:
        return str(value)
    except Exception:
        return ""


def is_struct_elem(obj: Any) -> bool:
    """Recognize a structure element by /S, even when optional /Type is absent.

    Real-world tagged PDFs commonly omit /Type /StructElem on structure-element
    dictionaries. The structure role (/S), such as /Document, /LBody, /P or
    /Span, is the reliable discriminator.
    """
    if not isinstance(obj, pikepdf.Dictionary):
        return False
    return obj.get("/S") is not None or pdf_string(obj.get("/Type")) == "/StructElem"


def expand_actual_text(original: str) -> str:
    """
    Expand known abbreviations wherever they occur and add exactly one
    leading and one trailing space to the complete ActualText value.

    The edge spaces are intentional: Acrobat's Actual Text property should
    expose a separator before and after this replacement text.
    """
    value = " ".join(original.split())
    if not value:
        return ""

    pattern = r"(?<![A-Za-z])(" + "|".join(
        re.escape(short)
        for short in sorted(ABBREVIATIONS, key=len, reverse=True)
    ) + r")(?![A-Za-z])"

    value = re.sub(
        pattern,
        lambda match: ABBREVIATIONS[match.group(1).upper()],
        value,
        flags=re.IGNORECASE,
    )

    # Strip any source-edge whitespace first, then add one ASCII space
    # at each edge. This prevents missing or duplicated boundary spaces.
    return f" {value.strip()} "


def get_page_map(pdf: pikepdf.Pdf) -> dict[tuple, tuple[int, Any]]:
    result = {}
    for page_no, page in enumerate(pdf.pages, start=1):
        result[obj_key(page.obj)] = (page_no, page.obj)
    return result


def get_number_tree_entry(node: Any, target_key: int):
    """Return the VALUE associated with target_key in a PDF number tree.

    A /Nums array stores alternating key/value pairs:
        [key_0, value_0, key_1, value_1, ...]

    The value for a page's /StructParents key is the page's MCID parent array.
    Returning the /Nums container itself is incorrect: it is only the
    number-tree index and is not the MCID array.
    """
    if not isinstance(node, pikepdf.Dictionary):
        return None

    nums = node.get("/Nums")
    if isinstance(nums, pikepdf.Array):
        for i in range(0, len(nums) - 1, 2):
            try:
                if int(nums[i]) == target_key:
                    return nums[i + 1]
            except Exception:
                continue

    kids = node.get("/Kids")
    if isinstance(kids, pikepdf.Array):
        for child in kids:
            found = get_number_tree_entry(child, target_key)
            if found is not None:
                return found
    return None


def update_parent_tree(
    pdf: pikepdf.Pdf,
    page_obj: Any,
    mcid: int,
    new_parent: Any,
    expected_parent: Any | None = None,
) -> None:
    """Change ParentTree[page.StructParents][MCID] after checking ownership."""
    struct_parents = page_obj.get("/StructParents")
    if struct_parents is None:
        raise TaggingError(
            f"Page containing MCID {mcid} has no /StructParents entry."
        )

    struct_root = pdf.Root.get("/StructTreeRoot")
    parent_tree = struct_root.get("/ParentTree") if struct_root else None
    if parent_tree is None:
        raise TaggingError("The PDF has no /StructTreeRoot /ParentTree.")

    parent_array = get_number_tree_entry(parent_tree, int(struct_parents))
    if parent_array is None:
        raise TaggingError(
            f"ParentTree entry for StructParents={int(struct_parents)} was not found."
        )

    if not isinstance(parent_array, pikepdf.Array):
        raise TaggingError("ParentTree page entry is not an array.")

    if mcid < 0 or mcid >= len(parent_array):
        raise TaggingError(
            f"MCID {mcid} is outside its ParentTree array (length {len(parent_array)})."
        )

    current_parent = parent_array[mcid]
    if expected_parent is not None and obj_key(current_parent) != obj_key(expected_parent):
        raise TaggingError(
            f"ParentTree ownership mismatch for MCID {mcid}. "
            "The existing structure reference does not match the expected owner; "
            "no output PDF was written."
        )
    parent_array[mcid] = new_parent


def collect_lbody_nodes(
    kid: Any,
    inherited_page: Any,
    page_map: dict[tuple, tuple[int, Any]],
    output: list[dict],
    visited: set[tuple],
) -> None:
    """Find LBody StructElem nodes recursively in the structure tree.

    /Pg is inherited from ancestor structure elements when it is omitted on
    a child. The traversal only records LBody nodes; content extraction is
    handled separately by get_lbody_mcids().
    """
    if isinstance(kid, pikepdf.Array):
        for item in kid:
            collect_lbody_nodes(item, inherited_page, page_map, output, visited)
        return

    if not isinstance(kid, pikepdf.Dictionary):
        # Integer MCIDs and other non-dictionary K entries are content, not
        # structure elements to search for additional LBody descendants.
        return

    kind = pdf_string(kid.get("/Type"))
    if kind in ("/MCR", "/OBJR"):
        return
    if not is_struct_elem(kid):
        return

    key = obj_key(kid)
    if key in visited:
        return
    visited.add(key)

    page_obj = kid.get("/Pg", inherited_page)
    role = pdf_string(kid.get("/S"))
    if role == "/LBody":
        # Keep the inherited page reference with this LBody for direct MCIDs.
        output.append({"element": kid, "page": page_obj})

    child_k = kid.get("/K")
    if child_k is not None:
        collect_lbody_nodes(child_k, page_obj, page_map, output, visited)


def collect_lbody_content(
    kid: Any,
    inherited_page: Any,
    current_owner: Any,
    output: list[tuple[Any, int, Any]],
) -> None:
    """Recursively collect (page, MCID, owning StructElem) under an LBody.

    The owner is the nearest StructElem whose /K contains the MCID/MCR.
    This distinction matters for ParentTree: MCIDs nested in a P element
    must continue to point to that P, not to the new outer Span.
    """
    if isinstance(kid, pikepdf.Array):
        for item in kid:
            collect_lbody_content(item, inherited_page, current_owner, output)
        return

    if isinstance(kid, int):
        if inherited_page is None:
            raise TaggingError(
                "An integer MCID has no inherited /Pg page reference."
            )
        output.append((inherited_page, int(kid), current_owner))
        return

    if not isinstance(kid, pikepdf.Dictionary):
        raise TaggingError(
            f"Unsupported child under LBody: {pdf_string(kid)}. "
            "The PDF has not been modified."
        )

    kind = pdf_string(kid.get("/Type"))
    if kind == "/MCR":
        if kid.get("/Stm") is not None:
            raise TaggingError(
                "An MCR references a Form XObject (/Stm). "
                "Form XObject MCIDs are not supported yet; no changes were made."
            )
        page_obj = kid.get("/Pg", inherited_page)
        mcid = kid.get("/MCID")
        if page_obj is None or mcid is None:
            raise TaggingError("An MCR is missing /Pg or /MCID.")
        output.append((page_obj, int(mcid), current_owner))
        return

    if kind == "/OBJR":
        # Object references (for example, annotations) are preserved inside
        # the wrapper Span but do not contribute page-text MCIDs.
        return

    if is_struct_elem(kid):
        child_page = kid.get("/Pg", inherited_page)
        collect_lbody_content(kid.get("/K"), child_page, kid, output)
        return

    raise TaggingError(
        f"Unsupported dictionary under LBody: {pdf_string(kid)}. "
        "The PDF has not been modified."
    )


def get_lbody_mcids(
    lbody: pikepdf.Dictionary,
    inherited_page: Any,
) -> list[tuple[Any, int, Any]]:
    """Return every descendant (page, MCID, nearest owning StructElem).

    Supports direct MCIDs, MCR dictionaries and nested structures such as
    LBody -> P -> MCID. Existing nested elements are preserved.
    """
    raw_k = lbody.get("/K")
    if raw_k is None:
        raise TaggingError("An LBody has no /K content reference.")

    found: list[tuple[Any, int, Any]] = []
    collect_lbody_content(raw_k, inherited_page, lbody, found)

    # Keep only unique references in source order. Duplicate references within
    # one LBody would otherwise cause duplicate text and ParentTree writes.
    unique = []
    seen = set()
    for page_obj, mcid, owner in found:
        key = (obj_key(page_obj), int(mcid))
        if key not in seen:
            seen.add(key)
            unique.append((page_obj, int(mcid), owner))

    if not unique:
        raise TaggingError("No page-content MCID references were found under an LBody.")
    return unique


def flatten_lbody_k_for_direct_span(
    kid: Any,
    inherited_page: Any,
    output: list[Any],
    mcid_pairs: list[tuple[Any, int]],
) -> None:
    """Flatten nested StructElems so Span contains marked content directly.

    Integer MCIDs are converted to explicit /MCR dictionaries with /Pg. This
    preserves page association when an LBody spans more than one page.
    Existing MCRs are normalized with an inherited /Pg when necessary.
    OBJR entries are retained. Intermediate StructElems such as /P are omitted.
    """
    if isinstance(kid, pikepdf.Array):
        for item in kid:
            flatten_lbody_k_for_direct_span(
                item, inherited_page, output, mcid_pairs
            )
        return

    if isinstance(kid, int):
        if inherited_page is None:
            raise TaggingError(
                f"MCID {int(kid)} has no page reference while flattening LBody."
            )
        mcid = int(kid)
        output.append(pikepdf.Dictionary({
            "/Type": pikepdf.Name("/MCR"),
            "/Pg": inherited_page,
            "/MCID": mcid,
        }))
        mcid_pairs.append((inherited_page, mcid))
        return

    if not isinstance(kid, pikepdf.Dictionary):
        raise TaggingError(
            f"Unsupported child while flattening LBody: {pdf_string(kid)}."
        )

    kind = pdf_string(kid.get("/Type"))
    if kind == "/MCR":
        if kid.get("/Stm") is not None:
            raise TaggingError(
                "An MCR references a Form XObject (/Stm). "
                "Form XObject MCIDs are not supported; no output was written."
            )
        page_obj = kid.get("/Pg", inherited_page)
        mcid_value = kid.get("/MCID")
        if page_obj is None or mcid_value is None:
            raise TaggingError("An MCR is missing /Pg or /MCID.")
        mcid = int(mcid_value)
        output.append(pikepdf.Dictionary({
            "/Type": pikepdf.Name("/MCR"),
            "/Pg": page_obj,
            "/MCID": mcid,
        }))
        mcid_pairs.append((page_obj, mcid))
        return

    if kind == "/OBJR":
        # Preserve annotation/object references without introducing a P wrapper.
        output.append(kid)
        return

    if is_struct_elem(kid):
        child_page = kid.get("/Pg", inherited_page)
        child_k = kid.get("/K")
        if child_k is not None:
            flatten_lbody_k_for_direct_span(
                child_k, child_page, output, mcid_pairs
            )
        return

    raise TaggingError(
        f"Unsupported dictionary while flattening LBody: {pdf_string(kid)}."
    )


def extract_text_by_mcid(
    pdf_path: Path,
    requested_pairs: set[tuple[int, int]],
) -> dict[tuple[int, int], str]:
    """
    Extract text belonging to exact page/MCID pairs using pdfplumber character
    metadata. MCID support is experimental in pdfplumber; the Span carry-forward
    handles a known nested-Span case documented by pdfplumber.
    """
    grouped: dict[tuple[int, int], list[dict]] = {
        pair: [] for pair in requested_pairs
    }

    with pdfplumber.open(str(pdf_path)) as pdf:
        for page_no in sorted({page for page, _ in requested_pairs}):
            if page_no < 1 or page_no > len(pdf.pages):
                raise TaggingError(f"Invalid referenced page number: {page_no}")

            page = pdf.pages[page_no - 1]
            current_mcid = None

            for char in page.chars:
                mcid = char.get("mcid")
                tag = char.get("tag")

                if mcid is not None:
                    current_mcid = int(mcid)
                    active_mcid = current_mcid
                elif tag == "Span" and current_mcid is not None:
                    # Some nested Span characters lose their MCID in pdfplumber.
                    active_mcid = current_mcid
                else:
                    active_mcid = None

                if active_mcid is not None:
                    key = (page_no, active_mcid)
                    if key in grouped:
                        grouped[key].append(char)

    result = {}
    for key, chars in grouped.items():
        if not chars:
            result[key] = ""
            continue
        # pdfplumber uses character positions to reconstruct spaces and lines.
        result[key] = " ".join(extract_text(chars, layout=False).split())

    return result


def text_for_lbody(
    mcid_pairs: list[tuple[Any, int, Any]],
    page_map: dict[tuple, tuple[int, Any]],
    mcid_text: dict[tuple[int, int], str],
) -> str:
    pieces = []
    for page_obj, mcid, _owner in mcid_pairs:
        page_info = page_map.get(obj_key(page_obj))
        if page_info is None:
            raise TaggingError("An LBody references a page outside this PDF.")
        page_no = page_info[0]
        text = mcid_text.get((page_no, mcid), "").strip()
        if text:
            pieces.append(text)

    original = " ".join(pieces).strip()
    if not original:
        raise TaggingError(
            "No text could be extracted from this LBody's exact MCID reference(s). "
            "The PDF may have unsupported or missing character-to-MCID mappings."
        )
    return original

def process_pdf(input_path: Path, output_path: Path) -> dict:
    plans: list[dict] = []

    if input_path.suffix.lower() != ".pdf":
        raise TaggingError("Input must be a PDF.")
    if input_path.resolve() == output_path.resolve():
        raise TaggingError("Output path must be different from input path.")

    with pikepdf.open(input_path) as pdf:
        struct_root = pdf.Root.get("/StructTreeRoot")
        if struct_root is None:
            raise TaggingError(
                "This PDF has no /StructTreeRoot. It does not appear to be a tagged PDF."
            )

        page_map = get_page_map(pdf)
        lbodies: list[dict] = []
        collect_lbody_nodes(
            struct_root.get("/K"), None, page_map, lbodies, set()
        )
        if not lbodies:
            raise TaggingError("No LBody structure elements were found.")

        # Preflight the complete file before changing any PDF objects.
        requested_pairs: set[tuple[int, int]] = set()
        claimed_pairs: dict[tuple[int, int], int] = {}
        for index, record in enumerate(lbodies, start=1):
            lbody = record["element"]
            content_refs = get_lbody_mcids(lbody, record["page"])
            normalized_refs = []
            for page_obj, mcid, owner in content_refs:
                page_info = page_map.get(obj_key(page_obj))
                if page_info is None:
                    raise TaggingError(
                        f"LBody {index} references a page outside this PDF."
                    )
                page_no, canonical_page = page_info
                pair = (page_no, int(mcid))
                previous = claimed_pairs.get(pair)
                if previous is not None and previous != index:
                    raise TaggingError(
                        f"Page {page_no}, MCID {mcid} is referenced by more than one LBody. "
                        "The processor will not guess which element owns this text."
                    )
                claimed_pairs[pair] = index
                requested_pairs.add(pair)
                normalized_refs.append((canonical_page, int(mcid), owner))

            plans.append({
                "index": index,
                "lbody": lbody,
                "content_refs": normalized_refs,
            })

        mcid_text = extract_text_by_mcid(input_path, requested_pairs)
        for plan in plans:
            original = text_for_lbody(plan["content_refs"], page_map, mcid_text)
            plan["original_text"] = original
            plan["actual_text"] = expand_actual_text(original)

        # Apply changes only after every LBody has passed extraction/preflight.
        for plan in plans:
            lbody = plan["lbody"]
            old_k = lbody.get("/K")
            parent_page = lbody.get("/Pg")
            if parent_page is None:
                unique_pages = {obj_key(page) for page, _, _ in plan["content_refs"]}
                if len(unique_pages) == 1:
                    parent_page = plan["content_refs"][0][0]

            # Remove intermediate structure elements (especially /P) from
            # beneath LBody. Span receives the original marked content directly.
            flattened_k: list[Any] = []
            flattened_pairs: list[tuple[Any, int]] = []
            flatten_lbody_k_for_direct_span(
                old_k, parent_page, flattened_k, flattened_pairs
            )

            expected_pairs = [
                (obj_key(page_obj), int(mcid))
                for page_obj, mcid, _owner in plan["content_refs"]
            ]
            flattened_pair_keys = [
                (obj_key(page_obj), int(mcid))
                for page_obj, mcid in flattened_pairs
            ]
            if len(flattened_pair_keys) != len(expected_pairs) or set(flattened_pair_keys) != set(expected_pairs):
                raise TaggingError(
                    "Flattening the LBody would change its MCID references. "
                    "No output PDF was written."
                )

            span_k = flattened_k[0] if len(flattened_k) == 1 else pikepdf.Array(flattened_k)
            span = pikepdf.Dictionary({
                "/Type": pikepdf.Name("/StructElem"),
                "/S": pikepdf.Name("/Span"),
                "/P": lbody,
                "/K": span_k,
                "/ActualText": pikepdf.String(plan["actual_text"]),
            })
            unique_pages = {obj_key(page) for page, _, _ in plan["content_refs"]}
            if len(unique_pages) == 1:
                span["/Pg"] = plan["content_refs"][0][0]
            span_ref = pdf.make_indirect(span)

            # The new Span is now the nearest structure element for every
            # MCID formerly nested beneath P or another child StructElem.
            lbody["/K"] = span_ref
            for page_obj, mcid, owner in plan["content_refs"]:
                update_parent_tree(
                    pdf, page_obj, mcid, span_ref, expected_parent=owner
                )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        pdf.save(output_path)

    return {
        "output_file": output_path.name,
        "lbody_processed": len(plans),
        "items": [
            {
                "lbody": plan["index"],
                "original_text": plan["original_text"],
                "actual_text": plan["actual_text"],
                "mcid_count": len(plan["content_refs"]),
            }
            for plan in plans
        ],
    }
