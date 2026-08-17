from parsing import parse_config


def test_parses_simple_pairs():
    assert parse_config("HOST=localhost\nPORT=5432") == {
        "HOST": "localhost",
        "PORT": "5432",
    }


def test_skips_blank_lines():
    assert parse_config("HOST=localhost\n\n") == {"HOST": "localhost"}
