import unicodedata

import pytest

from tankobox.domain.comic import Source
from tankobox.domain.merge import FieldValue, merge_scan

USER, PLUGIN, FILE, FILENAME = Source.USER, Source.PLUGIN, Source.FILE, Source.FILENAME


def test_scan_keeps_user_and_plugin_values_and_flags_the_conflict() -> None:
    stored = {"Series": FieldValue("Saga", USER, locked=True), "Writer": FieldValue("BKV", PLUGIN)}

    r = merge_scan(stored, file={"Series": "SAGA!", "Writer": "BKV"}, filename={})

    assert r.fields == stored
    assert r.conflicts == {"Series"}


def test_field_missing_from_file_does_not_clear_stored_value() -> None:
    stored = {"Publisher": FieldValue("Image", FILE)}

    assert merge_scan(stored, file={}, filename={}).fields == stored
    assert merge_scan(stored, file={"Publisher": ""}, filename={}).fields == stored


def test_file_value_replaces_filename_value() -> None:
    r = merge_scan(
        {"Series": FieldValue("saga", FILENAME)},
        file={"Series": "Saga"},
        filename={"Series": "saga"},
    )

    assert r.fields["Series"] == FieldValue("Saga", FILE)


def test_new_fields_take_the_file_value_first() -> None:
    r = merge_scan({}, file={"Series": "Saga"}, filename={"Series": "saga", "Number": "1"})

    assert r.fields == {"Series": FieldValue("Saga", FILE), "Number": FieldValue("1", FILENAME)}
    assert r.conflicts == set()


def test_renamed_file_updates_values_that_came_from_the_filename() -> None:
    r = merge_scan({"Number": FieldValue("1", FILENAME)}, file={}, filename={"Number": "2"})

    assert r.fields == {"Number": FieldValue("2", FILENAME)}


@pytest.mark.parametrize("source", [FILE, PLUGIN, USER])
def test_filename_never_replaces_a_higher_source_or_conflicts(source: Source) -> None:
    stored = {"Series": FieldValue("Saga", source)}

    r = merge_scan(stored, file={}, filename={"Series": "other"})

    assert r.fields == stored
    assert r.conflicts == set()


@pytest.mark.parametrize("source", [FILENAME, FILE, PLUGIN, USER])
def test_scan_never_changes_a_locked_field(source: Source) -> None:
    stored = {"Series": FieldValue("Saga", source, locked=True)}

    r = merge_scan(stored, file={"Series": "other"}, filename={"Series": "other"})

    assert r.fields == stored
    assert r.conflicts == ({"Series"} if source > FILE else set())


def test_same_text_in_another_unicode_form_is_not_a_conflict() -> None:
    stored = {"Series": FieldValue("ガ", USER)}

    r = merge_scan(stored, file={"Series": unicodedata.normalize("NFD", "ガ")}, filename={})

    assert r.conflicts == set()


def test_stored_values_are_not_modified_in_place() -> None:
    stored = {"Series": FieldValue("saga", FILENAME)}

    merge_scan(stored, file={"Series": "Saga"}, filename={})

    assert stored == {"Series": FieldValue("saga", FILENAME)}
