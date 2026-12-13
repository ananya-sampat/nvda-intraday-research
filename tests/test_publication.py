import pytest

from scripts.check_publication import check_markdown, check_text


def test_private_key_and_vendor_token_are_rejected_without_echoing_value():
    for value in ["db-" + "a" * 32, "-----BEGIN " + "PRIVATE KEY-----"]:
        with pytest.raises(ValueError) as failure:
            check_text(value, "example")
        assert value not in str(failure.value)


def test_credential_reference_and_relative_dataset_path_are_portable():
    check_text("os.environ['API_KEY']\ndata/processed/example", "source.py")
    with pytest.raises(ValueError, match="Machine-specific path"):
        check_text("/" + "Users" + "/account/Documents/example", "example")


def test_publication_rejects_embedded_trade_tables():
    with pytest.raises(ValueError, match="trade table"):
        check_markdown("| date | side | shares | price | exit_price |", "paper")
    check_markdown("| month | trades | average net P&L |", "paper")
