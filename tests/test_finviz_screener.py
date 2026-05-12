import pytest

from finvizfinance.constants import filter_dict, signal_dict
from finvizfinance.screener.overview import Overview


def _pick_representative_filter_option(filter_name: str) -> tuple[str, str]:
    """Pick a stable representative option for a declared filter."""
    options = filter_dict[filter_name]["option"]
    for option_name, url_code in options.items():
        if url_code != "":
            return option_name, url_code
    option_name, url_code = next(iter(options.items()))
    return option_name, url_code


DECLARED_FILTER_CASES = [
    (
        filter_name,
        *_pick_representative_filter_option(filter_name),
    )
    for filter_name in filter_dict
]


DECLARED_FILTER_CASES = [
    (
        filter_name,
        option_name,
        None if url_code == "" else f"{filter_dict[filter_name]['prefix']}_{url_code}",
    )
    for filter_name, option_name, url_code in DECLARED_FILTER_CASES
]


def test_set_filter_noop_leaves_default_request_params():
    overview = Overview()

    overview.set_filter()

    assert overview.request_params == {"v": overview.v_page}


@pytest.mark.parametrize("filter_name,option_name,expected_fragment", DECLARED_FILTER_CASES)
def test_set_filter_accepts_every_declared_filter_option(filter_name, option_name, expected_fragment):
    overview = Overview()

    overview.set_filter(filters_dict={filter_name: option_name})

    if expected_fragment is None:
        assert "f" not in overview.request_params
    else:
        assert overview.request_params["f"] == expected_fragment


def test_set_filter_combines_multiple_declared_filters_in_order():
    sample_filters = {}
    expected_fragments = []

    for filter_name in list(filter_dict.keys())[:3]:
        option_name, url_code = _pick_representative_filter_option(filter_name)
        sample_filters[filter_name] = option_name

        if url_code != "":
            expected_fragments.append(f"{filter_dict[filter_name]['prefix']}_{url_code}")

    overview = Overview()
    overview.set_filter(filters_dict=sample_filters)

    if expected_fragments:
        assert overview.request_params["f"] == ",".join(expected_fragments)
    else:
        assert "f" not in overview.request_params


def test_set_filter_supports_signal_and_ticker():
    signal_name = next(iter(signal_dict.keys()))
    overview = Overview()

    overview.set_filter(signal=signal_name, ticker="AAPL")

    assert overview.request_params["s"] == signal_dict[signal_name]
    assert overview.request_params["t"] == "AAPL"


def test_set_filter_rejects_invalid_filter_key():
    overview = Overview()

    with pytest.raises(ValueError, match="Invalid filter 'NotARealFilter'"):
        overview.set_filter(filters_dict={"NotARealFilter": "Anything"})


def test_set_filter_rejects_invalid_filter_option():
    filter_name = next(iter(filter_dict.keys()))
    overview = Overview()

    with pytest.raises(ValueError, match="Invalid filter option 'NotARealOption'"):
        overview.set_filter(filters_dict={filter_name: "NotARealOption"})


def test_set_filter_rejects_invalid_signal():
    overview = Overview()

    with pytest.raises(ValueError, match="Invalid signal 'NotARealSignal'"):
        overview.set_filter(signal="NotARealSignal")