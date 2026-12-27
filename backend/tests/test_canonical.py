"""Unit tests for dataset-grounded canonical query normalization and exact-number restaurant scoring."""

from app.services.canonical import normalize_city, normalize_cuisine, normalize_query
from app.services.catalog import _restaurant_match_score


def test_canonical_dish_aliases_and_hinglish():
    assert normalize_query("panr biryni") == "paneer biryani"
    assert normalize_query("chkn kati rolls") == "chicken kathi roll"
    assert normalize_query("golgappa") == "pani puri"
    assert normalize_query("idly sambhar") == "idli sambar"
    assert normalize_query("medu wada") == "medu vada"
    assert normalize_query("schezuan noodle") == "schezwan noodles"
    assert normalize_query("manchurin") == "manchurian"
    assert normalize_query("daal makhni") == "dal makhani"
    assert normalize_query("anda fried chawal") == "egg fried rice"
    assert normalize_query("jhinga curry") == "prawn curry"
    assert normalize_query("ras malai") == "rasmalai"
    assert normalize_query("cottage cheese tikka") == "paneer tikka"


def test_kung_pao_is_not_corrupted_to_pav():
    assert normalize_query("kung pao chkn") == "kung pao chicken"
    assert normalize_query("wada paav") == "vada pav"


def test_city_and_cuisine_aliases():
    assert normalize_city("blr") == "Bengaluru"
    assert normalize_city("banglore") == "Bengaluru"
    assert normalize_city("bombay") == "Mumbai"
    assert normalize_city("new delhi") == "Delhi"
    assert normalize_city("hyd") == "Hyderabad"
    assert normalize_city("madras") == "Chennai"
    assert normalize_cuisine("chaat") == "Street Food"
    assert normalize_cuisine("mithai") == "Desserts"
    assert normalize_cuisine("coastal") == "Seafood"


def test_numbers_and_vague_queries_preserved():
    assert normalize_query("Spice House 7") == "Spice House 7"
    assert normalize_query("something nice") == "something nice"
    assert normalize_query("make it two") == "make it two"


def test_exact_number_match_outranks_substring_number():
    s_r007 = _restaurant_match_score("Dosa Junction 7", "Spice House 7")
    s_79 = _restaurant_match_score("Spice Kitchen 79", "Spice House 7")
    assert s_r007 > s_79
