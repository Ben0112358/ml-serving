import base64

import pytest
from fastapi import HTTPException


@pytest.mark.parametrize(
    "filename", ["minutes.docx", "minutes.pdf", "minutes.odt"]
)
def test_unreadable_document_is_rejected_as_bad_request(
    ml_serving_env, filename
):
    from ml_serving.board_meeting_protocol.serving import FilePart, _text_of

    part = FilePart(
        filename=filename,
        content_base64=base64.b64encode(b"not a document").decode("ascii"),
    )
    with pytest.raises(HTTPException) as caught:
        _text_of(part)
    assert caught.value.status_code == 400


def _document_part(filename, add_members=None):
    import io
    import zipfile

    from docx import Document
    from odf.opendocument import OpenDocumentText
    from odf.text import P

    from ml_serving.board_meeting_protocol.serving import FilePart

    buffer = io.BytesIO()
    if filename.endswith(".docx"):
        document = Document()
        document.add_paragraph("Budget approved")
    else:
        document = OpenDocumentText()
        document.text.addElement(P(text="Budget approved"))
    document.save(buffer)
    if add_members is not None:
        with zipfile.ZipFile(buffer, "a", zipfile.ZIP_DEFLATED) as archive:
            add_members(archive)
    return FilePart(
        filename=filename,
        content_base64=base64.b64encode(buffer.getvalue()).decode("ascii"),
    )


def _add_large_member(archive):
    from ml_serving.board_meeting_protocol.serving import (
        MAX_UNCOMPRESSED_BYTES,
    )

    chunk = b"\0" * 1_000_000
    with archive.open("padding.bin", "w") as member:
        remaining = MAX_UNCOMPRESSED_BYTES
        while remaining:
            size = min(remaining, len(chunk))
            member.write(chunk[:size])
            remaining -= size


def _add_many_members(archive):
    from ml_serving.board_meeting_protocol.serving import MAX_ARCHIVE_MEMBERS

    for index in range(MAX_ARCHIVE_MEMBERS):
        archive.writestr(f"padding/{index}.xml", b"")


@pytest.mark.parametrize("filename", ["minutes.docx", "minutes.odt"])
@pytest.mark.parametrize("add_members", [_add_large_member, _add_many_members])
def test_oversized_archive_is_rejected_as_bad_request(
    ml_serving_env, filename, add_members
):
    from ml_serving.board_meeting_protocol.serving import _text_of

    part = _document_part(filename, add_members)
    with pytest.raises(HTTPException) as caught:
        _text_of(part)
    assert caught.value.status_code == 400
    assert caught.value.detail == f"Could not read {filename}"


def _mark_member_names_utf8_invalid(part):
    import struct

    from ml_serving.board_meeting_protocol.serving import FilePart

    raw = bytearray(base64.b64decode(part.content_base64))
    offset = raw.find(b"PK\x01\x02")
    flags = struct.unpack_from("<H", raw, offset + 8)[0]
    struct.pack_into("<H", raw, offset + 8, flags | 0x800)
    raw[offset + 46] = 0xFF
    return FilePart(
        filename=part.filename,
        content_base64=base64.b64encode(bytes(raw)).decode("ascii"),
    )


@pytest.mark.parametrize("filename", ["minutes.docx", "minutes.odt"])
def test_archive_with_undecodable_member_name_is_rejected_as_bad_request(
    ml_serving_env, filename
):
    from ml_serving.board_meeting_protocol.serving import _text_of

    part = _mark_member_names_utf8_invalid(_document_part(filename))
    with pytest.raises(HTTPException) as caught:
        _text_of(part)
    assert caught.value.status_code == 400


def test_archive_template_with_undecodable_member_name_is_bad_request(
    ml_serving_env,
):
    from ml_serving.board_meeting_protocol.serving import (
        RowIn,
        _style_template,
    )

    part = _mark_member_names_utf8_invalid(_document_part("finished.docx"))
    with pytest.raises(HTTPException) as caught:
        _style_template([RowIn(middle=part)], "new.docx")
    assert caught.value.status_code == 400


def test_oversized_archive_template_is_rejected_as_bad_request(
    ml_serving_env,
):
    from ml_serving.board_meeting_protocol.serving import (
        RowIn,
        _style_template,
    )

    row = RowIn(middle=_document_part("finished.docx", _add_many_members))
    with pytest.raises(HTTPException) as caught:
        _style_template([row], "new.docx")
    assert caught.value.status_code == 400


@pytest.mark.parametrize("filename", ["minutes.docx", "minutes.odt"])
def test_regular_archive_document_is_read(ml_serving_env, filename):
    from ml_serving.board_meeting_protocol.serving import _text_of

    assert "Budget approved" in _text_of(_document_part(filename))


def test_invalid_base64_is_rejected_as_bad_request(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import FilePart, _decode

    part = FilePart(filename="minutes.pdf", content_base64="AAAA!BBBB")
    with pytest.raises(HTTPException) as caught:
        _decode(part)
    assert caught.value.status_code == 400


def test_file_exceeding_max_bytes_is_rejected_as_bad_request(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import (
        MAX_FILE_BYTES,
        FilePart,
        _decode,
    )

    payload = b"a" * (MAX_FILE_BYTES + 1)
    part = FilePart(
        filename="minutes.pdf",
        content_base64=base64.b64encode(payload).decode("ascii"),
    )
    with pytest.raises(HTTPException) as caught:
        _decode(part)
    assert caught.value.status_code == 400


def test_file_at_max_bytes_is_accepted(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import (
        MAX_FILE_BYTES,
        FilePart,
        _decode,
    )

    payload = b"a" * MAX_FILE_BYTES
    part = FilePart(
        filename="minutes.pdf",
        content_base64=base64.b64encode(payload).decode("ascii"),
    )
    assert _decode(part) == payload


def test_unsupported_file_extension_is_rejected_as_bad_request(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import FilePart, _decode

    part = FilePart(
        filename="notes.txt",
        content_base64=base64.b64encode(b"plain text").decode("ascii"),
    )
    with pytest.raises(HTTPException) as caught:
        _decode(part)
    assert caught.value.status_code == 400


def test_empty_history_row_is_skipped(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import RowIn, _parse_row

    assert _parse_row(RowIn(note="   ", feedback="\n\t ")) is None


@pytest.mark.parametrize(
    "case",
    ["left_only", "middle_only", "note_only", "feedback_only"],
)
def test_incomplete_history_row_is_rejected_as_bad_request(
    ml_serving_env, case
):
    from ml_serving.board_meeting_protocol.serving import RowIn, _parse_row

    doc = _document_part("minutes.docx")
    rows = {
        "left_only": RowIn(left=doc),
        "middle_only": RowIn(middle=doc),
        "note_only": RowIn(note="keep formal tone"),
        "feedback_only": RowIn(feedback="shortened intro"),
    }
    with pytest.raises(HTTPException) as caught:
        _parse_row(rows[case])
    assert caught.value.status_code == 400


def test_complete_history_row_returns_text_and_trimmed_notes(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import RowIn, _parse_row

    row = RowIn(
        left=_document_part("notes.docx"),
        middle=_document_part("finished.odt"),
        note="  keep formal tone  ",
        feedback="\nshortened intro\t",
    )
    parsed = _parse_row(row)
    assert parsed is not None
    assert "Budget approved" in parsed["left"]
    assert "Budget approved" in parsed["middle"]
    assert parsed["note"] == "keep formal tone"
    assert parsed["right"] == "shortened intro"


def test_style_template_returns_none_without_middle_documents(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import (
        RowIn,
        _style_template,
    )

    assert _style_template([], "new.docx") == (None, None)
    assert _style_template([RowIn()], "new.docx") == (None, None)


def test_style_template_prefers_last_matching_file_type(ml_serving_env):
    from ml_serving.board_meeting_protocol.serving import (
        RowIn,
        _style_template,
    )

    first = _document_part("first.docx")
    second = _document_part("second.docx")
    other = _document_part("third.odt")
    rows = [RowIn(middle=first), RowIn(middle=second), RowIn(middle=other)]

    name, data = _style_template(rows, "new.docx")
    assert name == "second.docx"
    assert data == base64.b64decode(second.content_base64)


def test_style_template_falls_back_to_last_middle_when_no_type_matches(
    ml_serving_env,
):
    from ml_serving.board_meeting_protocol.serving import (
        RowIn,
        _style_template,
    )

    first = _document_part("first.docx")
    second = _document_part("second.odt")
    rows = [RowIn(middle=first), RowIn(middle=second)]

    name, data = _style_template(rows, "new.pdf")
    assert name == "second.odt"
    assert data == base64.b64decode(second.content_base64)
