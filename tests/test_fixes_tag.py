"""Spec for parse_fixes_tags. Every example below is a real line from mlx5 history."""

from fixes_finder.dataset.fixes_tag import FixesTag, parse_fixes_tags

STANDARD = """net/mlx5e: Fix peer flow lists handling

Some explanation of the bug.

Fixes: 9d608a40c2d4 ("net/mlx5e: TC, track peer flows in a vhca_id xarray")
Signed-off-by: Someone <someone@example.com>
"""


def test_standard_tag() -> None:
    assert parse_fixes_tags(STANDARD) == [
        FixesTag(sha="9d608a40c2d4", subject="net/mlx5e: TC, track peer flows in a vhca_id xarray")
    ]


def test_no_tag_returns_empty_list() -> None:
    assert parse_fixes_tags("net/mlx5: Cleanup\n\nNo tag here.\n") == []


def test_prose_mentioning_fixes_is_ignored() -> None:
    msg = "This\nfixes the failing ethtool -N command with flow-type ip4 or ip6.\n"
    assert parse_fixes_tags(msg) == []


def test_two_tags_in_order() -> None:
    msg = (
        'Fixes: d970812b91d0 ("net/mlx5: E-switch, Add eswitch helpers for SF vport")\n'
        'Fixes: 4519fc45beeb ("net/mlx5: DR, Keep track of hot ICM chunks")\n'
    )
    assert [t.sha for t in parse_fixes_tags(msg)] == ["d970812b91d0", "4519fc45beeb"]


def test_single_quotes() -> None:
    msg = "Fixes: 0ba422410bbf ('net/mlx5: Fix global UAR mapping')\n"
    assert parse_fixes_tags(msg) == [
        FixesTag(sha="0ba422410bbf", subject="net/mlx5: Fix global UAR mapping")
    ]


def test_parentheses_without_quotes() -> None:
    msg = "Fixes: 22e939a91dcb (net/mlx5: Update enable HCA dependency)\n"
    assert parse_fixes_tags(msg) == [
        FixesTag(sha="22e939a91dcb", subject="net/mlx5: Update enable HCA dependency")
    ]


def test_short_and_long_shas() -> None:
    msg = (
        'Fixes: 08fb1da ("net/mlx5e: Support DCBNL IEEE ETS")\n'
        'Fixes: 07bab9502641d ("net/mlx5: E-Switch, Refactor eswitch ingress acl codes")\n'
    )
    assert [t.sha for t in parse_fixes_tags(msg)] == ["08fb1da", "07bab9502641d"]


def test_subject_wrapped_onto_next_line_still_gives_sha() -> None:
    msg = "Fixes: 05ac2c0b7438 ('net/mlx5: Fix race between PCI error handlers and\nhealth work')\n"
    tags = parse_fixes_tags(msg)
    assert [t.sha for t in tags] == ["05ac2c0b7438"]
