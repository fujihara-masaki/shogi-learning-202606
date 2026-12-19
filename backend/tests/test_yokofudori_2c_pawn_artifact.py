import json
import hashlib
from collections import defaultdict
from pathlib import Path

import shogi
import pytest

import app.seed as seed_module
from app.database import get_connection, init_db
from app.seed import apply_bundled_wikipedia_opening_artifacts, seed_opening_catalog_if_empty, seed_openings_if_empty
from app.wikipedia_opening_importer import apply_wikipedia_opening_artifact, compare_canonical_to_runtime
from app.wikipedia_opening_validator import validate_wikipedia_opening_artifact


PATH = Path(__file__).parents[1] / "app/wikipedia_opening_artifacts/yokofudori-2c-pawn.json"
MOVES = "7g7f 3c3d 2g2f 8c8d 2f2e 8d8e 6i7h 4a3b 2e2d 2c2d 2h2d P*2c 2d3d 2b8h+ 7i8h B*2e".split()
MAIN_17 = "rook-3b-promote-17"
OTHER_17 = "rook-3f-17"
MAIN_KEYS = [f"main-{ply}" for ply in range(1, 17)] + [MAIN_17]
MAIN_MOVES = MOVES + ["3d3b+"]
DESCRIPTION = "横歩取りで後手が2三歩と打ち、角交換後に2五角と打つ基本戦法です。"


def artifact():
    return json.loads(PATH.read_text(encoding="utf-8"))


# Exact artifact exported with git show from the merged PR-E2f baseline, not a
# truncation of the new production artifact.
BASE_SHA = "3601e15d57d2bd4fa73de1a3d4c93f809d2764da"
OLD_PATH = Path(__file__).parent / "fixtures/yokofudori-2c-pawn-e2f.json"
# git show 55f86b256851d4dc904a50a0065473d3d78dbfdb:
#   backend/app/wikipedia_opening_artifacts/yokofudori-2c-pawn.json
# Git blob: c3652ee4062eeecffe0c5213dfd0e959f0c5511b (byte-identical).
E2G_PATH = Path(__file__).parent / "fixtures/yokofudori-2c-pawn-e2g.json"
TAIL = "B*4e 3d3e 4e2g+ B*1e 5a5b 3g3f 1c1d 1e4h".split()
E2H_PATH = Path(__file__).parent / "fixtures/yokofudori-2c-pawn-e2h.json"
SECTION = (
    "戦法の概要／導入、△2三歩からの展開（図1-Bへ至る基本16手、13手目▲2八飛／▲2六飛、"
    "△4五角変化の23手目まで）、▲3二飛成の変化・▲3六飛の変化（各冒頭）"
)


def test_exact_e2h_snapshot_and_reviewed_records():
    # Git blob b4fcb7050f7b6a799fdc09019a79ac630406365e at 49e45f45. Normalize checkout CRLF.
    raw = E2H_PATH.read_text(encoding="utf-8")
    assert hashlib.sha256(raw.encode()).hexdigest() == "3f29f5c9ce1b823690a2d977b599f7935b54239aafc81cb3c064ce0ef45efb07"
    old = json.loads(raw)
    assert validate_wikipedia_opening_artifact(old) == ()
    data = artifact()
    assert len(old["records"][0]["nodes"]) == 26
    assert data["records"][0]["nodes"][:26] == old["records"][0]["nodes"]
    # Reconstruct the approved pending candidate by changing only the review envelope.
    data["review"] = {
        "review_status": "pending",
        "legality_checks": {"backend_python_shogi": "pending", "frontend_tsshogi": "pending"},
    }
    candidate = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    assert hashlib.sha256(candidate).hexdigest() == "8a4d65fa68ea69ab757588d8935211afe83bf590629cb2f5823016ca1822cffb"
    assert sorted(d.code for d in validate_wikipedia_opening_artifact(data)) == [
        "review_legality_pending", "review_legality_pending", "review_pending"]


def test_exact_e2g_snapshot_utf8_content():
    # The committed Git blob was checked byte-for-byte against PR #76. Allow
    # Git's Windows CRLF checkout conversion while fixing all UTF-8 content.
    content = E2G_PATH.read_text(encoding="utf-8").encode("utf-8")
    assert hashlib.sha256(content).hexdigest() == "7713c1402afe0bde3bb2224139fa5a93637eef81db981b27048935286bbfa42c"


def test_contract_legality_sfens_and_branch_signature():
    data = artifact()
    old = json.loads(E2G_PATH.read_text(encoding="utf-8"))
    assert validate_wikipedia_opening_artifact(old) == ()
    assert validate_wikipedia_opening_artifact(data) == ()
    record = data["records"][0]
    assert (record["record_key"], record["line_key"], record["line_name"]) == (
        "wikipedia.yokofudori.pawn-2c", "wikipedia.yokofudori.pawn-2c", "横歩取り△2三歩")
    assert (record["provenance"], record["coverage_status"]) == ("A", "partial_explicit_sequence")
    assert record["revision"] == 92929426
    assert record["retrieved_date"] == "2026-12-17"
    assert data["review"]["reviewed_on"] == "2026-12-18"
    assert record["license"] == "CC BY-SA 4.0"
    assert "oldid=92929426" in record["source"]["url"]
    assert record["source"]["section"] == SECTION
    assert record["coverage"] == {
        "covered_through_ply": 17, "covered_through_move": "3d3b+", "omitted_after": {"usi": "3a3b"}}
    nodes = {node["key"]: node for node in record["nodes"]}
    # Retain every prior node, including its audit metadata, byte-for-value.
    assert len(old["records"][0]["nodes"]) == 24
    for node in old["records"][0]["nodes"]:
        assert nodes[node["key"]] == node
    assert [nodes[f"main-{ply}"]["usi"] for ply in range(1, 17)] == MOVES
    children = defaultdict(list)
    depths = {None: 0}
    for node in record["nodes"]:
        depth = depths[node["parent_key"]] + 1
        depths[node["key"]] = depth
        board = shogi.Board(node["from_sfen"])
        assert board.move_number == depth
        assert board.turn == (shogi.BLACK if depth % 2 else shogi.WHITE)
        assert node["from_sfen"] == (nodes[node["parent_key"]]["to_sfen"] if node["parent_key"] else shogi.STARTING_SFEN)
        move = shogi.Move.from_usi(node["usi"])
        assert move in board.legal_moves
        before_turn = board.turn
        board.push(move)
        assert board.turn != before_turn
        assert board.sfen() == node["to_sfen"]
        assert node["provenance"] == "A"
        assert board.move_number == depth + 1
        children[node["parent_key"]].append(node)
    for siblings in children.values():
        assert len({n["usi"] for n in siblings}) == len(siblings)
        assert len({n["sort_order"] for n in siblings}) == len(siblings)
        assert sum(n["is_main"] for n in siblings) == 1
    assert [(n["key"], n["usi"], n["sort_order"], n["is_main"]) for n in children["main-15"]] == [
        ("main-16", "B*2e", 0, True), ("bishop-4e-16", "B*4e", 1, False)]
    assert [(n["key"], n["usi"], n["sort_order"], n["is_main"]) for n in children["main-12"]] == [
        ("main-13", "2d3d", 0, True), ("rook-2h-13", "2d2h", 1, False), ("rook-2f-13", "2d2f", 2, False)]
    assert [(n["key"], n["usi"], n["sort_order"], n["is_main"]) for n in children["main-16"]] == [
        (MAIN_17, "3d3b+", 0, True), (OTHER_17, "3d3f", 1, False)]
    for ply, usi in enumerate(TAIL, 16):
        node = nodes[f"bishop-4e-{ply}"]
        assert node["usi"] == usi
        assert node["parent_key"] == ("main-15" if ply == 16 else f"bishop-4e-{ply - 1}")
        assert (node["sort_order"], node["is_main"]) == ((1, False) if ply == 16 else (0, True))
        assert node["variation_group"] == "△4五角の変化"

    def path(node):
        result = []
        while node:
            result.append(node["usi"])
            node = nodes.get(node["parent_key"])
        return result[::-1]

    leaves = [n for n in record["nodes"] if not children[n["key"]]]
    assert {n["key"]: path(n) for n in leaves} == {
        MAIN_17: MAIN_MOVES, OTHER_17: MOVES + ["3d3f"], "bishop-4e-23": MOVES[:15] + TAIL,
        "rook-2h-13": MOVES[:12] + ["2d2h"], "rook-2f-13": MOVES[:12] + ["2d2f"],
    }
    main = []
    parent = None
    while children[parent]:
        node = next(n for n in children[parent] if n["is_main"])
        main.append(node["usi"]); parent = node["key"]
    assert main == MAIN_MOVES
    assert (len(nodes), len(main), max(map(lambda n: len(path(n)), leaves)),
            sum(len(c) > 1 for c in children.values()), len(leaves)) == (28, 17, 23, 3, 5)
    square = lambda name: shogi.SQUARE_NAMES.index(name)
    before17 = shogi.Board(nodes["main-16"]["to_sfen"])
    assert before17.piece_at(square("3d")).symbol() == "R"
    assert before17.piece_at(square("3b")).symbol() == "g"
    assert before17.piece_at(square("3f")) is None
    assert before17.pieces_in_hand == [{shogi.BISHOP: 1, shogi.PAWN: 2}, {}]
    for key, replies in ((MAIN_17, ["3a3b", "8b3b"]), (OTHER_17, ["2e3f"])):
        end = shogi.Board(nodes[key]["to_sfen"])
        assert end.turn == shogi.WHITE and end.move_number == 18
        assert end.piece_at(square("3d")) is None
        if key == MAIN_17:
            assert end.piece_at(square("3b")).symbol() == "+R"
            assert end.pieces_in_hand == [{shogi.BISHOP: 1, shogi.GOLD: 1, shogi.PAWN: 2}, {}]
        else:
            assert end.piece_at(square("3f")).symbol() == "R"
            assert end.piece_at(square("3b")).symbol() == "g"
            assert end.pieces_in_hand == [{shogi.BISHOP: 1, shogi.PAWN: 2}, {}]
        assert all(shogi.Move.from_usi(reply) in end.legal_moves for reply in replies)
        assert not children[key]
    for dest, label in (("2h", "▲2八飛（相掛かりへ）"), ("2f", "▲2六飛（相掛かりへ）")):
        node = nodes[f"rook-{dest}-13"]
        assert node["variation_group"] == label
        assert node["source_section"] == "戦法の概要 > △2三歩からの展開（冒頭）"
        assert "14手目以降の具体的手順がない" in node["evidence_note"]
        board = shogi.Board(node["to_sfen"])
        assert board.piece_at(square(dest)).symbol() == "R"
        assert board.piece_at(square("2d")) is None
        assert board.piece_at(square("3d")).symbol() == "p"
        assert board.piece_at(square("8h")).symbol() == "B"
        assert board.piece_at(square("2b")).symbol() == "b"
        assert board.pieces_in_hand == [{shogi.PAWN: 1}, {}]
        assert board.turn == shogi.WHITE
    # Independent physical checks: 18 is promotion onto an EMPTY square, not capture.
    before18 = shogi.Board(nodes["bishop-4e-18"]["from_sfen"])
    after18 = shogi.Board(nodes["bishop-4e-18"]["to_sfen"])
    assert before18.piece_at(square("2g")) is None
    assert after18.piece_at(square("2g")).symbol() == "+b"
    assert after18.sfen().split()[1:3] == ["b", "B2P"]
    for ply in (21, 23):
        assert nodes[f"bishop-4e-{ply}"]["to_sfen"].split()[1:3] == ["w", "2P"]
    assert shogi.Board(nodes["bishop-4e-19"]["to_sfen"]).piece_at(square("1e")).symbol() == "B"
    assert shogi.Board(nodes["bishop-4e-21"]["to_sfen"]).piece_at(square("3f")).symbol() == "P"
    assert shogi.Board(nodes["bishop-4e-23"]["to_sfen"]).piece_at(square("4h")).symbol() == "B"


def assert_runtime_tree(conn, line_id):
    rows = conn.execute("SELECT * FROM opening_line_moves WHERE line_id=?", (line_id,)).fetchall()
    by = {row["move_key"]: row for row in rows}
    expected = {node["key"]: node for node in artifact()["records"][0]["nodes"]}
    assert len(rows) == len(by) == 28
    assert set(by) == set(expected)
    for key, node in expected.items():
        row = by[key]
        parent_id = by[node["parent_key"]]["id"] if node["parent_key"] else None
        assert (row["parent_move_id"], row["usi"], row["from_sfen"], row["to_sfen"],
                bool(row["is_main"]), row["sort_order"], row["variation_group"]) == (
                    parent_id, node["usi"], node["from_sfen"], node["to_sfen"],
                    node["is_main"], node["sort_order"], node["variation_group"])
    # opening_positions is a derived semantic-main index; row IDs may change.
    positions = conn.execute("SELECT ply,sfen FROM opening_positions WHERE line_id=? ORDER BY ply", (line_id,)).fetchall()
    assert [tuple(row) for row in positions] == [(0, artifact()["records"][0]["initial_sfen"])] + [
        (ply, expected[key]["to_sfen"]) for ply, key in enumerate(MAIN_KEYS, 1)]
    line = conn.execute("SELECT moves, comments FROM opening_lines WHERE id=?", (line_id,)).fetchone()
    assert json.loads(line["moves"]) == MAIN_MOVES
    assert json.loads(line["comments"]) == [by[key]["comment"] for key in MAIN_KEYS]
    return by


def test_fresh_and_existing_seed_are_idempotent_and_preserve_other_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOGI_DB_PATH", str(tmp_path / "seed.db"))
    init_db()
    conn = get_connection()
    try:
        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        apply_bundled_wikipedia_opening_artifacts(conn)
        protected = {}
        for name in ("横歩取り", "相横歩取り", "横歩取り△4五角", "横歩取り△3三桂", "横歩取り△3三角"):
            line = dict(conn.execute("SELECT * FROM opening_lines WHERE name=?", (name,)).fetchone())
            protected[name] = (line, [dict(row) for row in conn.execute("SELECT * FROM opening_line_moves WHERE line_id=? ORDER BY id", (line["id"],))])
        line = dict(conn.execute("SELECT * FROM opening_lines WHERE line_key='wikipedia.yokofudori.pawn-2c'").fetchone())
        rows = [dict(row) for row in conn.execute("SELECT * FROM opening_line_moves WHERE line_id=? ORDER BY id", (line["id"],))]
        assert (line["name"], line["seed_key"], len(rows)) == ("横歩取り△2三歩", "sample:横歩取り△2三歩", 28)
        assert_runtime_tree(conn, line["id"])
        assert compare_canonical_to_runtime(conn, artifact()["records"][0])["status"] == "unchanged"
        conn.execute("UPDATE opening_line_moves SET comment='runtime memo' WHERE line_id=? AND move_key='main-16'", (line["id"],))
        first_ids = [(row["id"], row["move_key"], row["parent_move_id"]) for row in rows]
        for _ in range(2):
            seed_openings_if_empty(conn)
            apply_bundled_wikipedia_opening_artifacts(conn)
            assert_runtime_tree(conn, line["id"])
            assert compare_canonical_to_runtime(conn, artifact()["records"][0])["status"] == "unchanged"
        after = [dict(row) for row in conn.execute("SELECT * FROM opening_line_moves WHERE line_id=? ORDER BY id", (line["id"],))]
        assert [(row["id"], row["move_key"], row["parent_move_id"]) for row in after] == first_ids
        assert next(row for row in after if row["move_key"] == "main-16")["comment"] == "runtime memo"
        for name, (old_line, old_nodes) in protected.items():
            current = dict(conn.execute("SELECT * FROM opening_lines WHERE id=?", (old_line["id"],)).fetchone())
            current_nodes = [dict(row) for row in conn.execute("SELECT * FROM opening_line_moves WHERE line_id=? ORDER BY id", (old_line["id"],))]
            current.pop("updated_at"); old_line.pop("updated_at")
            for row in current_nodes + old_nodes:
                row.pop("updated_at", None)
            assert current == old_line
            assert current_nodes == old_nodes
        assert len(protected["横歩取り"][1]) == 15
        assert len(protected["相横歩取り"][1]) == 24
        assert len(protected["横歩取り△4五角"][1]) == 35
        assert len(protected["横歩取り△3三桂"][1]) == 16
        assert len(protected["横歩取り△3三角"][1]) == 16
    finally:
        conn.close()


def test_upgrade_from_pre_e2e_database_adds_line_without_changing_existing_trees(tmp_path, monkeypatch):
    """Model an existing PR-E2d DB, excluding timestamps that imports refresh."""
    monkeypatch.setenv("SHOGI_DB_PATH", str(tmp_path / "upgrade.db"))
    init_db()
    conn = get_connection()
    original_lines = seed_module.SAMPLE_OPENING_LINES
    original_types = seed_module.OPENING_TYPE_SEEDS
    original_artifacts = seed_module.BUNDLED_WIKIPEDIA_OPENING_ARTIFACTS
    try:
        monkeypatch.setattr(seed_module, "SAMPLE_OPENING_LINES", [item for item in original_lines if item["name"] != "横歩取り△2三歩"])
        monkeypatch.setattr(seed_module, "OPENING_TYPE_SEEDS", [item for item in original_types if item[2] != "横歩取り△2三歩"])
        monkeypatch.setattr(seed_module, "BUNDLED_WIKIPEDIA_OPENING_ARTIFACTS", tuple(name for name in original_artifacts if name != "yokofudori-2c-pawn.json"))
        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        apply_bundled_wikipedia_opening_artifacts(conn)
        assert conn.execute("SELECT COUNT(*) FROM opening_types WHERE name_ja='横歩取り△2三歩'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM opening_lines WHERE name='横歩取り△2三歩'").fetchone()[0] == 0

        protected = {}
        line_columns = "id,line_key,seed_key,name,opening_type_id,opening_type,initial_sfen,moves,comments,tags,source_url,source_title,license,source_note,coverage_status,source_type,source_section,source_license,source_retrieved_at"
        node_columns = "id,line_id,ply,usi,from_sfen,to_sfen,comment,variation_group,parent_move_id,sort_order,move_key,is_main"
        for name in ("横歩取り", "相横歩取り", "横歩取り△4五角", "横歩取り△3三桂", "横歩取り△3三角"):
            line = conn.execute(f"SELECT {line_columns} FROM opening_lines WHERE name=?", (name,)).fetchone()
            conn.execute("UPDATE opening_line_moves SET comment=? WHERE line_id=? AND move_key='main-1'", (f"pre-E2f runtime memo: {name}", line["id"]))
        # Canonical import projects runtime-owned node comments back to the
        # legacy main-line comments array. Snapshot only after that projection.
        apply_bundled_wikipedia_opening_artifacts(conn)
        for name in ("横歩取り", "相横歩取り", "横歩取り△4五角", "横歩取り△3三桂", "横歩取り△3三角"):
            line = conn.execute(f"SELECT {line_columns} FROM opening_lines WHERE name=?", (name,)).fetchone()
            protected[name] = (
                dict(line),
                [dict(row) for row in conn.execute(f"SELECT {node_columns} FROM opening_line_moves WHERE line_id=? ORDER BY id", (line["id"],))],
            )

        def assert_protected_lines_unchanged():
            for name, expected in protected.items():
                line = conn.execute(f"SELECT {line_columns} FROM opening_lines WHERE name=?", (name,)).fetchone()
                nodes = conn.execute(f"SELECT {node_columns} FROM opening_line_moves WHERE line_id=? ORDER BY id", (line["id"],)).fetchall()
                assert dict(line) == expected[0]
                assert [dict(row) for row in nodes] == expected[1]

        def assert_added_line():
            own = conn.execute("SELECT * FROM opening_types WHERE name_ja='横歩取り△2三歩'").fetchall()
            line_rows = conn.execute("SELECT * FROM opening_lines WHERE line_key='wikipedia.yokofudori.pawn-2c'").fetchall()
            assert len(own) == len(line_rows) == 1
            parent = conn.execute("SELECT * FROM opening_types WHERE id=?", (own[0]["parent_id"],)).fetchone()
            category = conn.execute("SELECT * FROM opening_categories WHERE id=?", (own[0]["category_id"],)).fetchone()
            assert (parent["name_ja"], category["name_ja"], own[0]["description_short"]) == ("横歩取り", "相居飛車", DESCRIPTION)
            line = line_rows[0]
            nodes = conn.execute("SELECT * FROM opening_line_moves WHERE line_id=? ORDER BY ply", (line["id"],)).fetchall()
            assert (line["seed_key"], line["opening_type_id"], json.loads(line["moves"])) == ("sample:横歩取り△2三歩", own[0]["id"], MAIN_MOVES)
            assert_runtime_tree(conn, line["id"])
            assert [row["tag"] for row in conn.execute("SELECT tag FROM opening_tags WHERE line_id=?", (line["id"],))] == ["yokofudori"]
            assert compare_canonical_to_runtime(conn, artifact()["records"][0])["status"] == "unchanged"
            return own[0], line, nodes

        monkeypatch.setattr(seed_module, "SAMPLE_OPENING_LINES", original_lines)
        monkeypatch.setattr(seed_module, "OPENING_TYPE_SEEDS", original_types)
        monkeypatch.setattr(seed_module, "BUNDLED_WIKIPEDIA_OPENING_ARTIFACTS", original_artifacts)
        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        apply_bundled_wikipedia_opening_artifacts(conn)

        # Assert the first-add result before any runtime edit or repair-like
        # second import, then retain every new identity used by the tree.
        assert_protected_lines_unchanged()
        first_type, first_line, first_nodes = assert_added_line()
        first_identity = (
            first_type["id"],
            first_line["id"],
            [(row["id"], row["move_key"], row["parent_move_id"]) for row in first_nodes],
        )
        conn.execute(
            "UPDATE opening_line_moves SET comment='PR-E2f runtime memo' WHERE line_id=? AND move_key='main-16'",
            (first_line["id"],),
        )
        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        apply_bundled_wikipedia_opening_artifacts(conn)

        assert_protected_lines_unchanged()
        repeated_type, repeated_line, repeated_nodes = assert_added_line()
        repeated_identity = (
            repeated_type["id"],
            repeated_line["id"],
            [(row["id"], row["move_key"], row["parent_move_id"]) for row in repeated_nodes],
        )
        assert repeated_identity == first_identity
        assert next(row for row in repeated_nodes if row["move_key"] == "main-16")["comment"] == "PR-E2f runtime memo"
    finally:
        conn.close()


def test_api_catalog_projection_and_type_routes(client):
    summary = next(item for item in client.get("/api/openings").json() if item["name"] == "横歩取り△2三歩")
    detail = client.get(f"/api/openings/{summary['id']}").json()
    assert (summary["move_count"], len(detail["moves"]), detail["opening_type"]) == (17, 28, "相居飛車")
    assert [tag["tag"] for tag in detail["tags"]] == ["yokofudori"]
    assert detail["source"]["source_section"] == SECTION
    assert detail["source"]["source_retrieved_at"] == "2026-12-17"
    assert "各13手目で終端" in detail["source"]["source_note"]
    assert detail["source"]["source_note"] == artifact()["records"][0]["source_note"]
    assert "両方とも17手目までの部分収録" in detail["source"]["source_note"]
    # Reconstruct from API direct parents, independent of the API array order.
    by_id = {node["id"]: node for node in reversed(detail["moves"])}
    by_key = {node["move_key"]: node for node in by_id.values()}
    children = defaultdict(list)
    for node in by_id.values():
        children[node["parent_move_id"]].append(node)
    choices = sorted(children[by_key["main-12"]["id"]], key=lambda n: n["sort_order"])
    assert [(n["usi"], n["is_main"]) for n in choices] == [("2d3d", True), ("2d2h", False), ("2d2f", False)]
    at16 = sorted(children[by_key["main-16"]["id"]], key=lambda n: n["sort_order"])
    assert [(n["move_key"], n["usi"], n["is_main"]) for n in at16] == [
        (MAIN_17, "3d3b+", True), (OTHER_17, "3d3f", False)]
    assert len(by_id) == len(by_key) == 28
    assert sum(len(group) > 1 for group in children.values()) == 3
    assert sum(not children[node["id"]] for node in by_id.values()) == 5
    for key, expected in ((MAIN_17, MAIN_MOVES), (OTHER_17, MOVES + ["3d3f"]),
                          ("bishop-4e-23", MOVES[:15] + TAIL),
                          ("rook-2h-13", MOVES[:12] + ["2d2h"]), ("rook-2f-13", MOVES[:12] + ["2d2f"])):
        node, path = by_key[key], []
        assert not children[node["id"]]
        while node:
            path.append(node["usi"])
            node = by_id.get(node["parent_move_id"])
        assert path[::-1] == expected
    types = client.get("/api/opening-types").json()
    own = next(item for item in types if item["name_ja"] == "横歩取り△2三歩")
    parent = next(item for item in types if item["name_ja"] == "横歩取り")
    assert own["parent_id"] == parent["id"]
    assert own["description_short"] == DESCRIPTION
    assert any(item["id"] == summary["id"] for item in client.get(f"/api/opening-types/{own['id']}/lines").json())


def test_catalog_reseed_updates_old_description_without_changing_type_id(tmp_path, monkeypatch):
    monkeypatch.setenv("SHOGI_DB_PATH", str(tmp_path / "catalog.db"))
    init_db()
    conn = get_connection()
    try:
        seed_opening_catalog_if_empty(conn)
        row = conn.execute("SELECT id FROM opening_types WHERE name_ja='横歩取り△2三歩'").fetchone()
        conn.execute("UPDATE opening_types SET description_short='後手が3三桂と跳ねて角道を保つ横歩取りの戦法です。' WHERE id=?", (row["id"],))
        seed_opening_catalog_if_empty(conn)
        updated = conn.execute("SELECT id,description_short FROM opening_types WHERE name_ja='横歩取り△2三歩'").fetchone()
        assert (updated["id"], updated["description_short"]) == (row["id"], DESCRIPTION)
    finally:
        conn.close()


@pytest.mark.parametrize("snapshot,old_count", [
    (OLD_PATH, 16), (E2G_PATH, 24), (E2H_PATH, 26),
], ids=["e2f", "e2g", "e2h"])
def test_upgrade_from_exact_snapshots_preserves_ids_comments_and_other_lines(tmp_path, monkeypatch, snapshot, old_count):
    """Exact historical fixtures; compare the FIRST E2i import, then repeats."""
    monkeypatch.setenv("SHOGI_DB_PATH", str(tmp_path / "upgrade.db"))
    init_db()
    conn = get_connection()
    old_artifact = json.loads(snapshot.read_text(encoding="utf-8"))
    own_key = "wikipedia.yokofudori.pawn-2c"
    protected_names = ("横歩取り", "相横歩取り", "横歩取り△4五角", "横歩取り△3三桂", "横歩取り△3三角")

    def old_bundle():
        for filename in seed_module.BUNDLED_WIKIPEDIA_OPENING_ARTIFACTS:
            data = old_artifact if filename == PATH.name else json.loads((PATH.parent / filename).read_text(encoding="utf-8"))
            apply_wikipedia_opening_artifact(conn, data)

    def clean(row):
        return {key: value for key, value in dict(row).items() if key != "updated_at"}

    def line_and_nodes(key):
        line = conn.execute("SELECT * FROM opening_lines WHERE line_key=?", (key,)).fetchone()
        nodes = {row["move_key"]: clean(row) for row in conn.execute(
            "SELECT * FROM opening_line_moves WHERE line_id=?", (line["id"],))}
        return clean(line), nodes

    def catalog():
        return {table: [clean(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY id")]
                for table in ("opening_types", "opening_categories", "opening_tags")}

    def protected():
        # Include static lines without a canonical key. Derived position IDs may change.
        lines = [clean(row) for row in conn.execute(
            "SELECT * FROM opening_lines WHERE line_key<>? ORDER BY id", (own_key,))]
        nodes = [clean(row) for row in conn.execute(
            "SELECT * FROM opening_line_moves WHERE line_id IN "
            "(SELECT id FROM opening_lines WHERE line_key<>?) ORDER BY id", (own_key,))]
        positions = [tuple(row) for row in conn.execute(
            "SELECT line_id,ply,sfen FROM opening_positions WHERE line_id IN "
            "(SELECT id FROM opening_lines WHERE line_key<>?) ORDER BY line_id,ply", (own_key,))]
        return lines, nodes, positions

    try:
        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        old_bundle()
        old_line, old_nodes = line_and_nodes(own_key)
        assert len(old_nodes) == old_count
        assert json.loads(old_line["moves"]) == MOVES
        for key in old_nodes:
            conn.execute("UPDATE opening_line_moves SET comment=? WHERE id=?", (f"old memo {key}", old_nodes[key]["id"]))
        for name in protected_names:
            line_id = conn.execute("SELECT id FROM opening_lines WHERE name=?", (name,)).fetchone()[0]
            conn.execute("UPDATE opening_line_moves SET comment=? WHERE line_id=? AND move_key='main-1'",
                         (f"protected memo {name}", line_id))
        # Project legacy comments using the OLD baseline before taking snapshots.
        old_bundle()
        old_line, old_nodes = line_and_nodes(own_key)
        assert all(row["comment"] == f"old memo {key}" for key, row in old_nodes.items())
        old_comments = json.loads(old_line["comments"])
        assert old_comments == [f"old memo {key}" for key in MAIN_KEYS[:16]]
        assert compare_canonical_to_runtime(conn, old_artifact["records"][0])["status"] == "unchanged"
        old_protected, old_catalog = protected(), catalog()
        line_count = conn.execute("SELECT COUNT(*) FROM opening_lines").fetchone()[0]
        preserved_line_fields = (
            "id", "line_key", "seed_key", "name", "source_id", "opening_type_id", "opening_type",
            "initial_sfen", "tags", "source_url", "source_title", "license",
            "coverage_status", "source_type", "source_license", "created_at")

        def assert_preserved():
            current_line, current_nodes = line_and_nodes(own_key)
            assert {k: current_line[k] for k in preserved_line_fields} == {k: old_line[k] for k in preserved_line_fields}
            assert json.loads(current_line["moves"]) == json.loads(old_line["moves"]) + ["3d3b+"]
            assert json.loads(current_line["comments"]) == old_comments + [current_nodes[MAIN_17]["comment"]]
            assert len(current_nodes) == 28
            expected_added = {MAIN_17, OTHER_17}
            if old_count < 26:
                expected_added |= {"rook-2h-13", "rook-2f-13"}
            if old_count == 16:
                expected_added |= {f"bishop-4e-{ply}" for ply in range(16, 24)}
            assert set(current_nodes) - set(old_nodes) == expected_added
            for key, node in old_nodes.items():
                assert current_nodes[key] == node  # includes ID, direct parent and nonempty comments
            assert protected() == old_protected
            assert catalog() == old_catalog
            assert conn.execute("SELECT COUNT(*) FROM opening_lines").fetchone()[0] == line_count
            assert_runtime_tree(conn, current_line["id"])
            record = artifact()["records"][0]
            assert current_line["source_section"] == SECTION
            assert current_line["source_note"] == record["source_note"]
            assert current_line["source_retrieved_at"] == "2026-12-17"
            assert compare_canonical_to_runtime(conn, artifact()["records"][0])["status"] == "unchanged"
            return current_line, current_nodes

        seed_opening_catalog_if_empty(conn)
        seed_openings_if_empty(conn)
        apply_bundled_wikipedia_opening_artifacts(conn)
        # No repair-like second import before these upgrade assertions.
        first_line, first_nodes = assert_preserved()
        for key in set(first_nodes) - set(old_nodes):
            conn.execute("UPDATE opening_line_moves SET comment=? WHERE id=?", (f"E2i memo {key}", first_nodes[key]["id"]))
        expected = line_and_nodes(own_key)[1]
        for _ in range(2):
            seed_opening_catalog_if_empty(conn)
            seed_openings_if_empty(conn)
            apply_bundled_wikipedia_opening_artifacts(conn)
            current_line, current_nodes = assert_preserved()
            assert current_nodes == expected
            assert current_nodes[OTHER_17]["comment"] == f"E2i memo {OTHER_17}"
            assert json.loads(current_line["comments"]) == old_comments + [f"E2i memo {MAIN_17}"]
        assert first_line["id"] == old_line["id"]
    finally:
        conn.close()
