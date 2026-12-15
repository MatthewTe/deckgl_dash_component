import json

import pytest
from dash import Patch
from plotly.utils import PlotlyJSONEncoder

from dash_deckgl_map import CogLayer, layer_ops


def ops(patch: Patch):
    return json.loads(json.dumps(patch.to_plotly_json(), cls=PlotlyJSONEncoder))["operations"]


def test_to_dict_keeps_order_and_rejects_duplicates():
    layers = layer_ops.to_dict([CogLayer(id="b", url="u"), CogLayer(id="a", url="v")])
    assert list(layers) == ["b", "a"]
    with pytest.raises(ValueError, match="duplicate"):
        layer_ops.to_dict([CogLayer(id="a", url="u"), CogLayer(id="a", url="v")])


def test_add_assigns_by_id():
    layer = CogLayer(id="dem", url="u")
    assert ops(layer_ops.add(layer)) == [
        {"operation": "Assign", "location": ["dem"], "params": {"value": dict(layer)}}
    ]


def test_update_camel_cases_and_unsets():
    p = layer_ops.update("g", line_color=[1, 2, 3], opacity=0.5, unset=["fill_color"])
    assert ops(p) == [
        {"operation": "Assign", "location": ["g", "lineColor"], "params": {"value": [1, 2, 3]}},
        {"operation": "Assign", "location": ["g", "opacity"], "params": {"value": 0.5}},
        {"operation": "Delete", "location": ["g", "fillColor"], "params": {}},
    ]


def test_update_rejects_id_and_type():
    with pytest.raises(ValueError):
        layer_ops.update("g", type="cog")


def test_chaining_into_one_patch():
    p = layer_ops.remove("old")
    p = layer_ops.add(CogLayer(id="new", url="u"), patch=p)
    assert [o["operation"] for o in ops(p)] == ["Delete", "Assign"]


def test_reorder_validates():
    assert layer_ops.reorder(("a", "b")) == ["a", "b"]
    with pytest.raises(ValueError):
        layer_ops.reorder(["a", "a"])
