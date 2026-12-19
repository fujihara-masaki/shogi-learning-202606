import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { Position, Square, Color, PieceType } from "tsshogi";
import { applyOpeningPath, continueOpeningMainLine, expectedOpeningMove, flattenMainLine, openingFromImportedLine, enumerateOpeningTree, countOpeningBranchPoints, openingMainPathAt, openingPathState, openingNodeJumpAccessibleName, findOpeningChoiceIndex, pathBeforePreviousBranch } from "./openings";

type Node = { key: string; parent_key: string | null; usi: string; from_sfen: string; to_sfen: string; sort_order: number; is_main: boolean; variation_group: string };
type Record = { line_name: string; initial_sfen: string; nodes: Node[]; source: { url: string; title: string; section: string }; source_note: string; retrieved_date: string; license: string };
const path = fileURLToPath(new URL("../../../backend/app/wikipedia_opening_artifacts/yokofudori-2c-pawn.json", import.meta.url));
const record = (JSON.parse(readFileSync(path, "utf8")) as { records: Record[] }).records[0];

const byKey = new Map(record.nodes.map((node) => [node.key, node]));
const main = Array.from({ length: 16 }, (_, index) => byKey.get(`main-${index + 1}`)!);
const main17 = byKey.get("rook-3b-promote-17")!;
const other17 = byKey.get("rook-3f-17")!;
const mainMoves = [...main.map((node) => node.usi), "3d3b+"];
const tail = "B*4e 3d3e 4e2g+ B*1e 5a5b 3g3f 1c1d 1e4h".split(" ");
const branchPath = (ply: number): number[] => [...Array(15).fill(0), 1, ...Array(ply - 16).fill(0)];

function fixture(mainLast = false) {
  function sortOrder(node: Node) {
    if (!mainLast) return node.sort_order;
    if (node.parent_key === "main-12") return (node.sort_order + 2) % 3;
    if (node.parent_key === "main-16") return 1 - node.sort_order;
    return node.sort_order;
  }
  const ids = new Map(record.nodes.map((node, index) => [node.key, index + 1]));
  return openingFromImportedLine({ id: 203, name: record.line_name, opening_type: "相居飛車", initial_sfen: record.initial_sfen,
    moves: [...record.nodes].reverse().map((node) => ({ id: ids.get(node.key), parent_move_id: node.parent_key ? ids.get(node.parent_key)! : null,
      usi: node.usi, from_sfen: node.from_sfen, to_sfen: node.to_sfen,
      sort_order: sortOrder(node),
      is_main: node.is_main, move_key: node.key, variation_group: node.variation_group })),
    source: { name: record.source.title, license_name: record.license, license_url: "", source_url: record.source.url, source_section: record.source.section, source_note: record.source_note, source_retrieved_at: record.retrieved_date },
  });
}

describe("Yokofudori 2c pawn production canonical line", () => {
  it("validates all 28 edges and canonical SFENs with tsshogi", () => {
    expect(main.map((node) => node.usi)).toEqual("7g7f 3c3d 2g2f 8c8d 2f2e 8d8e 6i7h 4a3b 2e2d 2c2d 2h2d P*2c 2d3d 2b8h+ 7i8h B*2e".split(" "));
    expect(record.nodes).toHaveLength(28);
    expect(byKey.size).toBe(28);
    expect(Array.from({ length: 8 }, (_, index) => byKey.get(`bishop-4e-${16 + index}`)!.usi)).toEqual(tail);
    // Derive depths from direct parents. The SFEN counter must never supply its own expectation.
    const depths = new Map<string | null, number>([[null, 0]]);
    const initial = new Position().getSFEN(1);
    expect(record.initial_sfen).toBe(initial);
    for (const node of record.nodes) {
      const ply = depths.get(node.parent_key)! + 1;
      depths.set(node.key, ply);
      expect(node.from_sfen).toBe(node.parent_key ? byKey.get(node.parent_key)!.to_sfen : initial);
      const position = Position.newBySFEN(node.from_sfen)!;
      expect(position.getSFEN(ply)).toBe(node.from_sfen);
      expect(position.color).toBe(ply % 2 ? Color.BLACK : Color.WHITE);
      const move = position.createMoveByUSI(node.usi);
      expect(move).not.toBeNull();
      expect(position.isValidMove(move!)).toBe(true);
      expect(position.doMove(move!)).toBe(true);
      expect(position.color).toBe(ply % 2 ? Color.WHITE : Color.BLACK);
      expect(position.getSFEN(ply + 1)).toBe(node.to_sfen);
    }
  });

  it("builds, replays, jumps, steps back, and stops at the promoted rook", () => {
    const opening = fixture();
    expect(flattenMainLine(opening).map((node) => node.usi)).toEqual(mainMoves);
    expect(opening.moves).toHaveLength(1);
    expect(continueOpeningMainLine(opening, [])).toEqual(Array(17).fill(0));
    expect(expectedOpeningMove(opening, Array(15).fill(0))?.usi).toBe("B*2e");
    expect(expectedOpeningMove(opening, Array(16).fill(0))?.usi).toBe("3d3b+");
    const at = (ply: number) => applyOpeningPath(opening, Array(ply).fill(0));
    const expectCanonicalPosition = (ply: 11 | 12 | 15 | 16, hand: string, turn: "b" | "w") => {
      const result = at(ply);
      expect(result.moves).toHaveLength(ply);
      expect(result.moves.at(-1)?.usi).toBe(byKey.get(`main-${ply}`)!.usi);
      expect(result.position.getSFEN(ply + 1)).toBe(byKey.get(`main-${ply}`)!.to_sfen);
      const [, actualTurn, actualHand] = result.position.sfen.split(" ");
      expect({ turn: actualTurn, hand: actualHand }).toEqual({ turn, hand });
      return result;
    };

    // Applying shorter and longer production paths reconstructs the position;
    // a drop removed by undo returns to hand and redo consumes it again.
    expectCanonicalPosition(12, "P", "b");
    const beforePawnDrop = expectCanonicalPosition(11, "Pp", "w");
    expect(beforePawnDrop.position.sfen.split("/")[2]).toContain("p1pppp2p"); // 2三 is empty.
    expectCanonicalPosition(12, "P", "b");
    expect(expectedOpeningMove(opening, Array(12).fill(0))?.usi).toBe("2d3d");

    expectCanonicalPosition(16, "B2P", "b");
    const beforeBishopDrop = expectCanonicalPosition(15, "B2Pb", "w");
    expect(beforeBishopDrop.position.sfen.split("/")[4]).toBe("1p7"); // 2五 is empty.
    expectCanonicalPosition(16, "B2P", "b");
    expect(expectedOpeningMove(opening, Array(16).fill(0))?.usi).toBe("3d3b+");
    expect(expectedOpeningMove(opening, Array(17).fill(0))).toBeNull();
    expect(at(8).moves).toHaveLength(8);
  });
  it("preserves selected branches, jumps, undo/redo, and semantic-main switching", () => {
    const opening = fixture();
    const entries = enumerateOpeningTree(opening);
    const leaves = entries.filter(({ node }) => !node.next?.length);
    expect([entries.length, flattenMainLine(opening).length, Math.max(...entries.map((entry) => entry.path.length)), countOpeningBranchPoints(opening), leaves.length]).toEqual([28, 17, 23, 3, 5]);
    expect(leaves.map(({ node }) => node.usi).sort()).toEqual(["1e4h", "2d2f", "2d2h", "3d3b+", "3d3f"]);
    const choices = applyOpeningPath(opening, Array(15).fill(0)).steps.at(-1)!.node.next!;
    expect(choices.map((node) => node.usi)).toEqual(["B*2e", "B*4e"]);
    expect(findOpeningChoiceIndex(choices, { usi: "B*2e" })).toBe(0);
    expect(findOpeningChoiceIndex(choices, { usi: "B*4e" })).toBe(1);
    expect(continueOpeningMainLine(opening, [])).toEqual(Array(17).fill(0));
    const fullBranch = branchPath(23);
    expect(continueOpeningMainLine(opening, branchPath(16))).toEqual(fullBranch);
    expect(expectedOpeningMove(opening, fullBranch)).toBeNull();
    expect(applyOpeningPath(opening, fullBranch).moves.map((move) => move.usi)).toEqual([...main.slice(0, 15).map((node) => node.usi), ...tail]);

    // Jump to every new node, then undo/redo: parent IDs govern the shuffled input.
    for (let ply = 16; ply <= 23; ply += 1) {
      const path = branchPath(ply);
      const canonical = byKey.get(`bishop-4e-${ply}`)!;
      const entry = entries.find(({ node }) => node.id.endsWith(`-bishop-4e-${ply}`))!;
      expect(entry.path).toEqual(path);
      const result = applyOpeningPath(opening, entry.path);
      expect(result.moves).toHaveLength(ply);
      expect(result.position.getSFEN(ply + 1)).toBe(canonical.to_sfen);
      expect(result.steps.at(-1)!.node.sourceNote).toBe(record.source_note);
      expect(result.steps.at(-1)!.node.sourceUrl).toContain("oldid=92929426");
      expect(result.steps.at(-1)!.node.sourceSection).toBe(record.source.section);
      expect(openingPathState(path, path)).toBe("current");
      expect(openingPathState(path.slice(0, -1), path)).toBe("ancestor");
      expect(openingPathState(Array(16).fill(0), path)).toBe("other");
      const undone = path.slice(0, -1);
      expect(applyOpeningPath(opening, undone).position.getSFEN(ply)).toBe(canonical.from_sfen);
      expect([...undone, path.at(-1)!]).toEqual(path);
      expect(continueOpeningMainLine(opening, path)).toEqual(fullBranch);
    }
    for (const ply of [21, 23]) {
      expect(applyOpeningPath(opening, branchPath(ply)).position.sfen.split(" ").slice(1, 3)).toEqual(["w", "2P"]);
    }
    expect(applyOpeningPath(opening, branchPath(18)).position.sfen.split(" ").slice(1, 3)).toEqual(["b", "B2P"]);
    expect(applyOpeningPath(opening, branchPath(19)).position.sfen.split(" ").slice(1, 3)).toEqual(["w", "2P"]);
    const mainPath = openingMainPathAt(opening, fullBranch.slice(0, 15));
    expect(mainPath).toEqual(Array(16).fill(0));
    const restored = applyOpeningPath(opening, mainPath);
    expect(restored.moves.map((move) => move.usi)).toEqual(main.map((node) => node.usi));
    expect(continueOpeningMainLine(opening, mainPath)).toEqual(Array(17).fill(0));
    expect(restored.position.getSFEN(17)).toBe(byKey.get("main-16")!.to_sfen);
    expect(openingNodeJumpAccessibleName(opening, mainPath)).toContain("△2三歩基本手順、経路");
    expect(openingNodeJumpAccessibleName(opening, fullBranch)).toContain("△4五角の変化、経路");
    expect(applyOpeningPath(opening, []).position.sfen).toBe(record.initial_sfen);
  });

  it("replays both 13th-move leaves, preserving the pawn, bishops, hands and selection", () => {
    const opening = fixture();
    const parentPath = Array(12).fill(0);
    const choices = applyOpeningPath(opening, parentPath).steps.at(-1)!.node.next!;
    expect(choices.map((n) => [n.usi, n.isMain])).toEqual([["2d3d", true], ["2d2h", false], ["2d2f", false]]);
    for (const [index, usi, rank, label] of [
      [1, "2d2h", 8, "▲2八飛（相掛かりへ）"], [2, "2d2f", 6, "▲2六飛（相掛かりへ）"],
    ] as const) {
      const path = [...parentPath, index];
      const result = applyOpeningPath(opening, path);
      expect(result.moves.map((m) => m.usi)).toEqual([..."7g7f 3c3d 2g2f 8c8d 2f2e 8d8e 6i7h 4a3b 2e2d 2c2d 2h2d P*2c".split(" "), usi]);
      expect(result.position.board.at(new Square(2, rank))).toEqual({ color: Color.BLACK, type: PieceType.ROOK });
      expect(result.position.board.at(new Square(2, 4))).toBeNull();
      expect(result.position.board.at(new Square(3, 4))).toEqual({ color: Color.WHITE, type: PieceType.PAWN });
      expect(result.position.board.at(new Square(8, 8))).toEqual({ color: Color.BLACK, type: PieceType.BISHOP });
      expect(result.position.board.at(new Square(2, 2))).toEqual({ color: Color.WHITE, type: PieceType.BISHOP });
      expect(result.position.sfen.split(" ").slice(1, 3)).toEqual(["w", "P"]);
      expect(result.steps.at(-1)!.node.next ?? []).toHaveLength(0);
      expect(expectedOpeningMove(opening, path)).toBeNull();
      expect(continueOpeningMainLine(opening, path)).toEqual(path);
      expect(openingPathState(path, path)).toBe("current");
      expect(openingPathState(parentPath, path)).toBe("ancestor");
      expect(openingNodeJumpAccessibleName(opening, path)).toBe(`13手目 ${usi}、USI ${usi}、${label}、経路 ${[...Array(12).fill(1), index + 1].join("-")}、ここへ移動`);
      expect(result.steps.at(-1)!.node.sourceNote).toBe(record.source_note);
      expect(result.steps.at(-1)!.node.sourceUrl).toContain("oldid=92929426");
      const undone = path.slice(0, -1);
      expect(applyOpeningPath(opening, undone).moves).toHaveLength(12);
      expect(applyOpeningPath(opening, [...undone, index]).position.sfen).toBe(result.position.sfen);
      const switched = openingMainPathAt(opening, undone);
      expect(switched).toEqual(Array(13).fill(0)); // switch selects ONLY one move
      expect(applyOpeningPath(opening, switched).moves.at(-1)!.usi).toBe("2d3d");
      expect(continueOpeningMainLine(opening, switched)).toEqual(Array(17).fill(0));
    }
  });

  it("accepts both rook moves at main-16, keeping the gold only on the retreat path", () => {
    const opening = fixture();
    const parent = Array(16).fill(0);
    const before = applyOpeningPath(opening, parent);
    const choices = before.steps.at(-1)!.node.next!;
    expect(choices.map((n) => [n.usi, n.isMain])).toEqual([["3d3b+", true], ["3d3f", false]]);
    expect(findOpeningChoiceIndex(choices, { usi: "3d3b" })).toBe(-1);
    expect(before.position.board.at(new Square(3, 4))).toEqual({ color: Color.BLACK, type: PieceType.ROOK });
    expect(before.position.board.at(new Square(3, 2))).toEqual({ color: Color.WHITE, type: PieceType.GOLD });
    expect(before.position.board.at(new Square(3, 6))).toBeNull();
    for (const [i, node] of [main17, other17].entries()) {
      expect([node.parent_key, node.sort_order, node.is_main]).toEqual(["main-16", i, i === 0]);
      expect(findOpeningChoiceIndex(choices, { usi: node.usi })).toBe(i);
      const path = [...parent, i];
      const entry = enumerateOpeningTree(opening).find((e) => e.node.id.endsWith("-" + node.key))!;
      expect(entry.path).toEqual(path);
      const { position, moves } = applyOpeningPath(opening, path);
      expect(moves.map((m) => m.usi)).toEqual([...mainMoves.slice(0, 16), node.usi]);
      expect(position.getSFEN(18)).toBe(node.to_sfen);
      expect(position.color).toBe(Color.WHITE);
      expect(position.board.at(new Square(3, 4))).toBeNull();
      if (i === 0) {
        expect(position.board.at(new Square(3, 2))).toEqual({ color: Color.BLACK, type: PieceType.DRAGON });
        expect(position.sfen.split(" ")[2]).toBe("BG2P");
      } else {
        expect(position.board.at(new Square(3, 2))).toEqual({ color: Color.WHITE, type: PieceType.GOLD });
        expect(position.board.at(new Square(3, 6))).toEqual({ color: Color.BLACK, type: PieceType.ROOK });
        expect(position.sfen.split(" ")[2]).toBe("B2P");
      }
      for (const usi of i === 0 ? ["3a3b", "8b3b"] : ["2e3f"]) {
        expect(position.isValidMove(position.createMoveByUSI(usi)!)).toBe(true);
      }
      expect(expectedOpeningMove(opening, path)).toBeNull();
      expect(continueOpeningMainLine(opening, path)).toEqual(path);
      expect(pathBeforePreviousBranch(opening, path)).toEqual(parent);
      expect(applyOpeningPath(opening, path.slice(0, -1)).position.getSFEN(17)).toBe(node.from_sfen);
      expect(openingMainPathAt(opening, path.slice(0, -1))).toEqual([...parent, 0]);
    }
  });

  it("keeps semantic main independent from sibling display order and reversed API input", () => {
    const opening = fixture(true);
    const choices = applyOpeningPath(opening, Array(12).fill(0)).steps.at(-1)!.node.next!;
    expect(choices.map((n) => n.usi)).toEqual(["2d2h", "2d2f", "2d3d"]);
    const expectedPath = [...Array(12).fill(0), 2, 0, 0, 0, 1];
    const at16 = expectedPath.slice(0, 16);
    expect(applyOpeningPath(opening, at16).steps.at(-1)!.node.next!.map((n) => n.usi)).toEqual(["3d3f", "3d3b+"]);
    expect(openingMainPathAt(opening, at16)).toEqual(expectedPath);
    expect(continueOpeningMainLine(opening, [])).toEqual(expectedPath);
    expect(flattenMainLine(opening).map((n) => n.usi)).toEqual(mainMoves);
    expect(openingMainPathAt(opening, Array(12).fill(0))).toEqual([...Array(12).fill(0), 2]);
    expect(applyOpeningPath(opening, expectedPath).moves.at(-1)!.usi).toBe("3d3b+");
  });
});
