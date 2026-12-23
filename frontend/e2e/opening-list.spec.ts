import { expect, test, type Page, type Route } from "@playwright/test";
import type { OpeningSummary, OpeningType } from "../src/api/client";

function type(id: number, name_ja: string, opening_line_count: number, category_id = 1) {
  return { id, name_ja, opening_line_count, category_id, category_name_ja: category_id === 1 ? "相居飛車" : "未分類" };
}

function line(id: number, name: string, opening_type_id: number | null) {
  return { id, name, opening_type_id, move_count: 1, tags: ["legacy"] };
}

const pawn = "横歩取り△2三歩";
const initial = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1";
const fail = (route: Route) => route.fulfill({ status: 503, json: { detail: "unavailable" } });

async function fixture(page: Page) {
  const data = {
    types: [
      type(1, "横歩取り", 1), type(2, "横歩取り△4五角", 1), type(3, "相掛かり", 0),
      type(4, "未分類", 0, 2), type(5, "準備中の戦型", 0),
      ...Array.from({ length: 16 }, (_, i) => type(20 + i, `戦型${i}`, 0)),
      type(6, "同名", 2), type(7, "矢倉", 1), type(8, pawn, 1),
    ],
    lines: [
      line(41, "別手順", 1), line(42, "角の手順", 2), line(43, "旧手順", null),
      line(44, "同じ名前", 6), line(45, "同じ名前", 6), line(46, "矢倉", 7), line(47, "歩の手順", 8),
    ],
    extraRequests: [] as string[],
  };
  await page.route("**/api/opening-categories", (route) => route.fulfill({ json: [
    { id: 1, name_ja: "相居飛車" }, { id: 2, name_ja: "未分類" },
  ] }));
  await page.route("**/api/openings/tags", (route) => route.fulfill({ json: [
    { tag: "a", label: "タグA", count: 4 }, { tag: "b", label: "タグB", count: 1 },
  ] }));
  await page.route("**/api/opening-types**", (route) => {
    const url = new URL(route.request().url());
    if (url.pathname !== "/api/opening-types") {
      data.extraRequests.push(url.pathname);
      return fail(route);
    }
    const category = Number(url.searchParams.get("category_id"));
    return route.fulfill({ json: data.types.filter((t) => !category || t.category_id === category) });
  });
  await page.route(/\/api\/openings(\?.*)?$/, (route) => {
    const tag = new URL(route.request().url()).searchParams.get("tag");
    const ids = tag === "a" ? [43, 44, 45, 47] : [46];
    return route.fulfill({ json: data.lines.filter((l) => !tag || ids.includes(l.id)) });
  });
  await page.route(/\/api\/openings\/\d+$/, (route) => {
    const path = new URL(route.request().url()).pathname;
    data.extraRequests.push(path);
    const item = data.lines.find((l) => l.id === Number(path.split("/").at(-1)));
    if (!item) return fail(route);
    return route.fulfill({ json: {
      ...item, initial_sfen: initial, opening_type: "試験", tags: [],
      moves: [{ id: 1, usi: "7g7f", parent_move_id: null, is_main: true }],
    } });
  });
  return data;
}

const card = (page: Page, name: string) => page.getByTestId("opening-type-card").filter({
  has: page.getByRole("heading", { name, exact: true }),
});
const search = (page: Page) => page.getByRole("searchbox");
const back = (page: Page) => page.getByRole("link", { name: "← 定跡一覧へ" });

test.describe("A-1 固定一覧", () => {
  test("検索確定・表記ゆれと1件の直接開始、複数展開で追加取得しない", async ({ page }) => {
    const data = await fixture(page);
    await page.goto("/openings");
    const yagura = card(page, "矢倉");
    await expect(yagura).toContainText("2つの手順");
    await expect(yagura.getByRole("link")).toHaveCount(0);
    await yagura.getByRole("button").click();
    await expect(yagura.getByRole("link")).toHaveCount(2);
    await expect(yagura.getByRole("link").first()).toHaveAttribute("href", "/openings/46");
    const length = await page.evaluate(() => history.length);
    await search(page).focus();
    await search(page).dispatchEvent("compositionstart");
    await page.keyboard.insertText("矢倉の出だし");
    await expect(search(page)).toBeFocused();
    await expect(yagura).toContainText("2つの手順");
    await search(page).dispatchEvent("compositionend");
    await expect(yagura).toContainText("1つの手順");
    await expect(yagura.getByRole("button")).toHaveCount(0);
    await expect(yagura.getByRole("link")).toHaveAttribute("href", "/openings/yagura-foundation");
    await search(page).fill("矢倉");
    await expect(yagura).toContainText("2つの手順");
    for (const q of ["2三歩", "２三歩", "23歩", "横歩取り２３歩"]) {
      await search(page).fill(q);
      await expect(page.getByTestId("opening-type-card")).toHaveCount(1);
      await expect(card(page, pawn).getByRole("link")).toHaveAttribute("href", "/openings/47");
    }
    expect(await page.evaluate(() => history.length)).toBe(length);
    expect(data.extraRequests).toEqual([]);
    await search(page).press("Tab");
    await page.keyboard.press("Tab");
    await expect(card(page, pawn).getByRole("link")).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/openings\/47$/);
    await expect(page.getByRole("heading", { name: "歩の手順" })).toBeVisible();
    await page.goBack();
    await search(page).fill("矢倉の出だし");
    await yagura.getByRole("link").click();
    await expect(page).toHaveURL(/\/openings\/yagura-foundation$/);
  });

  test("筋を省いた検索で戦型名・手順名から重複なく正しい手順へ進める", async ({ page }) => {
    const data = await fixture(page);
    data.types.push(type(9, "手順名で一致する戦型", 2));
    data.lines.push(line(48, "横歩取り△3三桂", 9), line(49, "別の手順", 9));
    await page.goto("/openings");
    for (const [q, title, name, id] of [
      ["三歩", pawn, "歩の手順", 47],
      ["五角", "横歩取り△4五角", "角の手順", 42],
      ["三桂", "手順名で一致する戦型", "横歩取り△3三桂", 48],
    ] as const) {
      await search(page).fill(q);
      await expect(page.getByTestId("opening-type-card-title")).toHaveText([title]);
      const link = card(page, title).getByRole("link");
      await expect(link).toHaveAttribute("href", `/openings/${id}`);
      await expect(link).toContainText(name);
      await link.click();
      await expect(page.locator(".opening-study-page h1")).toHaveText(name);
      await back(page).click();
      await expect(search(page)).toHaveValue(q);
      await expect(link).toBeFocused();
    }
  });

  test("高速な連続入力で URL の更新を待たずに入力した文字を保持する", async ({ page }) => {
    await fixture(page);
    await page.goto("/openings");
    const input = search(page);
    await input.pressSequentially("23");
    await page.keyboard.insertText("歩");
    await expect(input).toHaveValue("23歩");
    await expect(input).toBeFocused();
    await expect.poll(() => new URL(page.url()).searchParams.get("q")).toBe("23歩");
    await expect(card(page, pawn).getByRole("link")).toHaveAttribute("href", "/openings/47");
    await page.getByRole("button", { name: "条件を解除" }).click();
    await expect(input).toHaveValue("");
    await expect(page).toHaveURL(/\/openings$/);
  });

  test("準備中・固定・未分類・同名別ID、カテゴリ＋タグ＋検索、条件解除", async ({ page }) => {
    const data = await fixture(page);
    await page.goto("/openings");
    await expect(card(page, "準備中の戦型")).toContainText("定跡手順は準備中");
    await expect(card(page, "相掛かり").getByRole("link")).toHaveAttribute("href", "/openings/static-rook-rapid-attack");
    await expect(card(page, "未分類").getByRole("link")).toHaveAttribute("href", "/openings/43");
    await page.getByRole("button", { name: "相居飛車" }).click();
    await page.getByRole("combobox").selectOption("a");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(2);
    await expect(page.getByTestId("opening-type-card-title")).toHaveText(["同名", pawn]);
    await expect(card(page, "未分類")).toHaveCount(0);
    await expect(page).toHaveURL(/\/openings\?category=1&tag=a$/);
    await search(page).fill("同じ");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(1);
    const same = card(page, "同名");
    await same.getByRole("button").click();
    await expect(same.getByRole("link", { name: /同じ名前/ })).toHaveCount(2);
    await expect(same.getByRole("link").first()).toHaveAttribute("href", "/openings/44");
    await expect(same.getByRole("link").last()).toHaveAttribute("href", "/openings/45");
    await expect(page).toHaveURL(`/openings?category=1&tag=a&q=${encodeURIComponent("同じ")}&type=6`);
    await page.reload();
    await expect(same.getByRole("link")).toHaveCount(2);
    await expect(search(page)).toHaveValue("同じ");
    await expect(page.getByRole("combobox")).toHaveValue("a");
    await expect(page.getByRole("button", { name: "相居飛車" })).toHaveAttribute("aria-pressed", "true");
    await search(page).fill("矢倉");
    await expect(page.getByTestId("opening-types-empty")).toContainText("条件に合う手順はありません");
    await page.getByRole("button", { name: "条件を解除" }).click();
    await expect(page).toHaveURL(/\/openings$/);
    await expect(page.getByTestId("opening-type-card")).toHaveCount(data.types.length);
    await expect(card(page, "矢倉")).toContainText("2つの手順");
  });

  for (const order of ["カテゴリ→タグ", "タグ→カテゴリ", "カテゴリ→タグ→検索"] as const) {
    test(`再描画を挟まずに条件を変更しても選択を保持する（${order}）`, async ({ page }) => {
      await fixture(page);
      await page.goto("/openings");
      const category = page.getByRole("button", { name: "相居飛車" });
      await expect(page.getByRole("option", { name: /タグA/ })).toHaveCount(1);
      // Playwright の操作間隔や実行環境に依存せず、同じタスク内で続けて入力する。
      await category.evaluate((button: HTMLButtonElement, order) => {
        const select = document.querySelector<HTMLSelectElement>(".opening-tag-filter select")!;
        const chooseTag = () => {
          select.value = "a";
          select.dispatchEvent(new Event("change", { bubbles: true }));
        };
        if (order === "タグ→カテゴリ") chooseTag();
        button.click();
        if (order !== "タグ→カテゴリ") chooseTag();
        if (order === "カテゴリ→タグ→検索") {
          const input = document.querySelector<HTMLInputElement>('input[type="search"]')!;
          input.setRangeText("三歩");
          input.dispatchEvent(new Event("input", { bubbles: true }));
        }
      }, order);
      const q = order === "カテゴリ→タグ→検索" ? "三歩" : "";
      const url = "/openings?category=1&tag=a" + (q ? "&q=" + encodeURIComponent(q) : "");
      await expect(page).toHaveURL(url);
      await expect(category).toHaveAttribute("aria-pressed", "true");
      await expect(page.getByRole("combobox")).toHaveValue("a");
      await expect(search(page)).toHaveValue(q);
      await expect(page.getByTestId("opening-type-card-title")).toHaveText(q ? [pawn] : ["同名", pawn]);
      if (q) {
        const link = card(page, pawn).getByRole("link");
        await link.click();
        await expect(page).toHaveURL("/openings/47");
        await back(page).click();
        await expect(page).toHaveURL(url);
        await expect(link).toBeFocused();
        await expect(search(page)).toHaveValue(q);
      }
    });
  }

  test("条件解除直後に再選択しても以前のタグ・検索・展開は戻らない", async ({ page }) => {
    await fixture(page);
    await page.goto("/openings?category=1&tag=a&q=同じ&type=6");
    await expect(card(page, "同名").getByRole("link")).toHaveCount(2);
    const category = page.getByRole("button", { name: "未分類" });
    await category.evaluate((button: HTMLButtonElement) => {
      document.querySelector<HTMLButtonElement>(".opening-filter-fields button")!.click();
      button.click();
    });
    await expect(page).toHaveURL("/openings?category=2");
    await expect(category).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("combobox")).toHaveValue("");
    await expect(search(page)).toHaveValue("");
    await expect(page.getByTestId("opening-type-card-title")).toHaveText(["未分類"]);
  });

  test("カテゴリを切り替えた後に古い応答が届いても最新のカテゴリとタグを使う", async ({ page }) => {
    await fixture(page);
    const slow = "**/api/opening-types?category_id=2";
    let release!: () => void;
    const delayed = new Promise<void>((done) => { release = done; });
    await page.route(slow, async (route) => {
      await delayed;
      await route.fallback();
    });
    await page.goto("/openings?tag=a");
    await expect(page.getByTestId("opening-type-card-title")).toHaveText(["未分類", "同名", pawn]);
    const requested = page.waitForRequest(slow);
    await page.getByRole("button", { name: "未分類" }).click();
    await requested;
    await expect(page.getByTestId("opening-type-card")).toHaveCount(0);
    const category = page.getByRole("button", { name: "相居飛車" });
    await category.click();
    await expect(page.getByTestId("opening-type-card-title")).toHaveText(["同名", pawn]);
    const response = page.waitForResponse(slow);
    release();
    await response;
    await expect(page).toHaveURL("/openings?category=1&tag=a");
    await expect(category).toHaveAttribute("aria-pressed", "true");
    await expect(page.getByRole("combobox")).toHaveValue("a");
    await expect(page.getByTestId("opening-type-card-title")).toHaveText(["同名", pawn]);
  });

  for (const mobile of [false, true]) {
    test.describe(mobile ? "360×800" : "1280×720", () => {
      test.use({ viewport: mobile ? { width: 360, height: 800 } : { width: 1280, height: 720 }, hasTouch: mobile });
      test("下部の直接リンクと複数選択で位置・フォーカスを復元", async ({ page }) => {
        await fixture(page);
        await page.goto("/openings?category=1");
        for (const multiple of [false, true]) {
          const target = card(page, multiple ? "矢倉" : pawn);
          if (multiple) await target.getByRole("button").click();
          const link = target.getByRole("link").last();
          await link.evaluate((el) => el.scrollIntoView({ block: "center" }));
          const url = page.url();
          const top = await link.evaluate((el) => el.getBoundingClientRect().top);
          expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(300);
          expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
          if (mobile) await link.tap();
          else await link.click();
          await expect(page.getByTestId("shogi-board")).toBeVisible();
          await expect(page.getByTestId("opening-study-page")).toBeFocused();
          expect(await page.evaluate(() => window.scrollY)).toBe(0);
          await expect(page.getByTestId("shogi-board")).toBeInViewport();
          if (mobile === multiple) await page.goBack();
          else await back(page).click();
          await expect(page).toHaveURL(url);
          await expect(link).toBeFocused();
          expect(Math.abs(await link.evaluate((el) => el.getBoundingClientRect().top) - top)).toBeLessThan(2);
        }
      });
    });
  }

  test("タグの逆順応答と再要求失敗で古い直接リンクを復活させない", async ({ page }) => {
    await fixture(page);
    let release!: () => void;
    const delayed = new Promise<void>((done) => { release = done; });
    let failing = false;
    await page.route("**/api/openings?tag=a", async (route) => {
      if (failing) return fail(route);
      await delayed;
      await route.fallback();
    });
    await page.goto("/openings");
    await expect(card(page, pawn).getByRole("link")).toBeVisible();
    const select = page.getByRole("combobox");
    const requested = page.waitForRequest("**/api/openings?tag=a");
    await select.selectOption("a");
    await requested;
    await expect(page.getByRole("status")).toContainText("読み込み中");
    await expect(page.getByTestId("opening-type-list").getByRole("link")).toHaveCount(0);
    await expect(page.getByTestId("opening-types-empty")).toHaveCount(0);
    await select.selectOption("b");
    await expect(card(page, "矢倉").getByRole("link")).toHaveAttribute("href", "/openings/46");
    const response = page.waitForResponse("**/api/openings?tag=a");
    release();
    await response;
    await expect(page).toHaveURL("/openings?tag=b");
    await expect(select).toHaveValue("b");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(1);
    await expect(card(page, "矢倉")).toBeVisible();
    await select.selectOption("a");
    await expect(card(page, pawn)).toBeVisible();
    await select.selectOption("");
    await expect(card(page, "相掛かり")).toBeVisible();
    failing = true;
    await select.selectOption("a");
    await expect(page.getByRole("alert")).toContainText("学習手順の取得に失敗");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(0);
    await expect(page.getByTestId("opening-types-empty")).toHaveCount(0);
    failing = false;
    await page.getByRole("button", { name: "学習手順を再試行" }).click();
    await expect(card(page, pawn)).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("件数不一致は戦型と手順を1回再取得し、解消しない場合は手動のみ", async ({ page }) => {
    const data = await fixture(page);
    const item = data.types.find((t) => t.name_ja === pawn)!;
    let types = 0;
    let lines = 0;
    await page.goto("/openings");
    await expect(card(page, pawn)).toBeVisible();
    await page.getByRole("combobox").selectOption("a");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(3);
    item.opening_line_count = 2;
    await page.getByRole("button", { name: "相居飛車" }).click();
    await expect(page.getByTestId("opening-type-card")).toHaveCount(2);
    await expect(card(page, pawn).getByRole("link")).toBeVisible();
    page.on("request", (req) => {
      const url = new URL(req.url());
      if (url.pathname === "/api/opening-types") types++;
      if (url.pathname === "/api/openings") lines++;
    });
    await page.getByRole("combobox").selectOption("");
    await expect(card(page, pawn).getByRole("alert")).toContainText("件数が一致しません");
    await expect(card(page, pawn).getByRole("link")).toHaveCount(0);
    await expect(card(page, "横歩取り").getByRole("link")).toBeVisible();
    await search(page).fill("歩の手順");
    await expect(card(page, pawn).getByRole("alert")).toBeVisible();
    expect([types, lines]).toEqual([1, 2]);
    item.opening_line_count = 1;
    await page.getByRole("button", { name: "戦型と手順を再試行" }).click();
    await expect(card(page, pawn).getByRole("link")).toHaveAttribute("href", "/openings/47");
    expect([types, lines]).toEqual([2, 3]);
  });

  test("選択肢と手順一覧の障害を個別に復旧し、検索時は救済経路を隠す", async ({ page }) => {
    const data = await fixture(page);
    let unavailable = true;
    await page.route("**/api/opening-categories", (route) => unavailable ? fail(route) : route.fallback());
    await page.route("**/api/openings", (route) => unavailable ? fail(route) : route.fallback());
    await page.route("**/api/opening-types/7/lines", (route) => route.fulfill({ json: [data.lines[5]] }));
    await page.goto("/openings?category=1");
    await expect(page.getByRole("alert")).toContainText("カテゴリの取得に失敗");
    await expect(page.getByText(/手順の総数は不明.*未分類/)).toBeVisible();
    const yagura = card(page, "矢倉");
    await yagura.getByRole("button").click();
    await expect(yagura.getByRole("link")).toHaveCount(2);
    await search(page).fill("矢倉");
    await expect(page.getByTestId("opening-type-card")).toHaveCount(0);
    await expect(page.getByTestId("opening-types-empty")).toHaveCount(0);
    unavailable = false;
    await page.getByRole("button", { name: "学習手順を再試行" }).click();
    await expect(yagura).toContainText("2つの手順");
    await expect(page.getByRole("alert")).toContainText("カテゴリの取得に失敗");
    await page.getByRole("button", { name: "カテゴリを再試行" }).click();
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "相居飛車" })).toHaveAttribute("aria-pressed", "true");
  });

  test("対象が消えた場合は戦型、戦型も消えたら見出しへ戻る", async ({ page }) => {
    const data = await fixture(page);
    await page.goto("/openings");
    const target = card(page, pawn);
    await target.getByRole("link").click();
    await expect(page.getByTestId("shogi-board")).toBeVisible();
    data.lines.at(-1)!.id = 48;
    await back(page).click();
    await expect(target.getByRole("heading")).toBeFocused();
    await target.getByRole("link").click();
    await expect(page.getByTestId("shogi-board")).toBeVisible();
    data.types.pop();
    await page.goBack();
    await expect(page.getByRole("heading", { name: "戦型一覧" })).toBeFocused();
  });

  test("タグ・検索・展開を保持し、復帰待ち中の利用者のスクロールを優先する", async ({ page }) => {
    await fixture(page);
    await page.addInitScript(() => {
      Object.defineProperty(window, "sessionStorage", { get() { throw new Error("storage disabled"); } });
    });
    await page.goto("/openings?category=1&tag=a&q=同じ&type=6");
    const link = card(page, "同名").getByRole("link").last();
    await link.click();
    await expect(page.getByTestId("shogi-board")).toBeVisible();
    await back(page).click();
    await expect(link).toBeFocused();
    await expect(search(page)).toHaveValue("同じ");
    await expect(page.getByRole("combobox")).toHaveValue("a");
    await page.getByRole("button", { name: "条件を解除" }).click();
    const direct = card(page, pawn).getByRole("link");
    await direct.click();
    await expect(page.getByTestId("shogi-board")).toBeVisible();
    let release!: () => void;
    const delay = new Promise<void>((done) => { release = done; });
    await page.route("**/api/openings/tags", async (route) => {
      await delay;
      await route.fallback();
    });
    await page.goBack();
    await expect(direct).toBeVisible();
    await expect(page.getByRole("status")).toContainText("読み込み中");
    await page.mouse.wheel(0, 220);
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100);
    const position = await page.evaluate(() => window.scrollY);
    release();
    await expect(page.getByRole("status")).toHaveCount(0);
    await expect(direct).not.toBeFocused();
    expect(await page.evaluate(() => window.scrollY)).toBe(position);
  });

  test("不正な手順で残りを直接開始せず、戦型取得失敗時の固定枠は条件外と示す", async ({ page }) => {
    const data = await fixture(page);
    data.lines[5].move_count = 0;
    await page.goto("/openings?q=矢倉の出だし");
    const yagura = card(page, "矢倉");
    await expect(yagura.getByRole("alert")).toContainText("不整合");
    await expect(yagura.getByRole("link")).toHaveCount(0);
    data.lines[5].move_count = 1;
    await yagura.getByRole("button", { name: "戦型と手順を再試行" }).click();
    await expect(yagura.getByRole("link")).toHaveAttribute("href", "/openings/yagura-foundation");
    await page.route("**/api/opening-types**", fail);
    await page.goto("/openings?tag=a&q=一致なし");
    const fallback = page.getByTestId("opening-static-fallback");
    await expect(fallback).toContainText("絞り込み条件に関係なく");
    await expect(fallback.getByRole("link")).toHaveCount(3);
    await expect(page.getByTestId("opening-types-empty")).toHaveCount(0);
  });

  test("直リンク・不正ID・詳細503・有効なサンプルの入口", async ({ page }) => {
    await fixture(page);
    for (const id of ["missing", "sample-", "sample-1e3", "sample-0", "999"]) {
      await page.goto(`/openings/${id}`);
      await expect(page.getByRole("alert")).toBeVisible();
      await expect(back(page)).toHaveAttribute("href", "/openings");
      await back(page).click();
      await expect(page).toHaveURL(/\/openings$/);
    }
    await page.route("**/api/learning-samples/5", (route) => route.fulfill({ json: {
      id: 5, opening_name: "試験", sfen: initial, candidates: [{ move_usi: "7g7f" }],
    } }));
    await page.goto("/openings/sample-5");
    await expect(page.getByRole("heading", { name: "試験 サンプル #5" })).toBeVisible();
    await expect(back(page)).toHaveAttribute("href", "/openings");
  });
});

// 画面の分類・検索・集計関数は使わず、戦型と手順を所属 ID で突き合わせる。
test("A-2 隔離DBの全戦型・全リンクと詳細、タグ一致IDを照合", async ({ page, request }) => {
  test.setTimeout(180_000);
  const api = `http://127.0.0.1:${process.env.E2E_BACKEND_PORT ?? "8000"}/api`;
  const types: OpeningType[] = await (await request.get(`${api}/opening-types`)).json();
  const lines: OpeningSummary[] = await (await request.get(`${api}/openings`)).json();
  const fixed = [
    { type: "相掛かり", name: "居飛車急戦の基本", id: "static-rook-rapid-attack", move_count: 4 },
    { type: "矢倉", name: "矢倉の出だし", id: "yagura-foundation", move_count: 3 },
    { type: "四間飛車", name: "四間飛車の基本", id: "fourth-file-rook", move_count: 3 },
  ];
  expect(types.some((t) => t.name_ja === pawn)).toBeTruthy();
  const tagged: OpeningSummary[] = await (await request.get(`${api}/openings?tag=haya_ishida`)).json();
  const ids = new Set(tagged.map((l) => l.id));
  expect(ids.size).toBeGreaterThan(0);
  await page.goto("/openings");
  for (const tag of ["", "haya_ishida"]) {
    if (tag) await page.getByRole("combobox").selectOption(tag);
    const expected = types.map((t) => {
      const db = lines.filter((l) => (l.opening_type_id === t.id ||
        (l.opening_type_id === null && t.name_ja === "未分類" && t.category_name_ja === "未分類"))
        && (!tag || ids.has(l.id)));
      const candidates = [...db, ...fixed.filter((l) => !tag && l.type === t.name_ja)];
      return { t, candidates };
    }).filter(({ candidates }) => !tag || candidates.length);
    await expect(page.getByTestId("opening-type-card")).toHaveCount(expected.length);
    for (const { t, candidates } of expected) {
      const group = card(page, t.name_ja);
      if (!candidates.length) {
        await expect(group).toContainText("定跡手順は準備中");
        await expect(group.locator("button, a")).toHaveCount(0);
        continue;
      }
      await expect(group).toContainText(`${candidates.length}つの手順を学べます`);
      if (candidates.length === 1) {
        await expect(group.getByRole("button")).toHaveCount(0);
      } else {
        await expect(group.getByRole("link")).toHaveCount(0);
        await group.getByRole("button", { name: "手順を見る" }).click();
      }
      await expect(group.getByRole("link")).toHaveCount(candidates.length);
      for (const [i, candidate] of candidates.entries()) {
        const item = group.getByTestId("opening-type-line-card").nth(i);
        const link = item.getByRole("link");
        await expect(item).toContainText(`${candidate.move_count}手`);
        await expect(link).toContainText(candidate.name);
        await expect(link).toHaveAttribute("href", `/openings/${candidate.id}`);
        await link.click();
        await expect(page).toHaveURL(new RegExp(`/openings/${candidate.id}$`));
        await expect(page.locator(".opening-study-page h1")).toHaveText(candidate.name);
        await expect(page.getByTestId("shogi-board")).toBeVisible();
        await page.goBack();
        await expect(link).toBeFocused();
      }
    }
  }
});
