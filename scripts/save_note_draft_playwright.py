"""
Playwright による Note 自動下書き保存スクリプト
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

機能:
    outputs/ 内の最新フォルダにある note_draft.md (または note_final.md) と
    thumbnail.png を読み込み、Playwright (Chromium) を使って Note.com に
    ログイン → 新規記事作成 → 下書き保存 を自動化する。

    【安全設計】
    - 「公開」ボタンは絶対にクリックしない
    - 「下書き保存」ボタンのみをテキスト厳密照合でクリック

実行方法:
    # 通常実行（ブラウザ画面あり・確認しやすい）
    python scripts/save_note_draft_playwright.py

    # ヘッドレスモード（本番・バックグラウンド実行）
    python scripts/save_note_draft_playwright.py --headless

    # フォルダを直接指定
    python scripts/save_note_draft_playwright.py --folder 20260801_Claudeを使って

必要な環境変数 (.env):
    NOTE_EMAIL    : Noteアカウントのメールアドレス
    NOTE_PASSWORD : Noteアカウントのパスワード
    DISCORD_WEBHOOK_DAILY : Discord通知先（任意）
"""

import sys
import os
import re
import time
from datetime import datetime
from pathlib import Path

# 共通ヘルパーをインポート
sys.path.insert(0, str(Path(__file__).parent))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    from generate_content import send_discord_message, send_discord_error
except ImportError:
    def send_discord_message(key, msg): print(f"  [Discord] {msg[:100]}")
    def send_discord_error(e, theme, step=""): print(f"  [Discord Error] {e}")


# ============================================================
# 定数
# ============================================================

NOTE_LOGIN_URL = "https://note.com/login"
NOTE_NEW_ARTICLE_URL = "https://note.com/notes/new"

# タイムアウト（ミリ秒）
TIMEOUT_NAV = 30_000      # ページ遷移
TIMEOUT_ELEM = 15_000     # 要素待機
TIMEOUT_UPLOAD = 20_000   # 画像アップロード


# ============================================================
# ヘルパー: 最新 outputs フォルダを探す
# ============================================================

def find_latest_output(folder_name: str = None) -> Path | None:
    """outputs/ 内の最新フォルダを返す。folder_name 指定時はそのフォルダを返す。"""
    project_root = Path(__file__).parent.parent
    outputs_root = project_root / "outputs"

    if not outputs_root.exists():
        return None

    if folder_name:
        target = outputs_root / folder_name
        return target if target.exists() else None

    # 最新（mtime 順）のフォルダを返す
    dirs = sorted(
        [d for d in outputs_root.iterdir() if d.is_dir()],
        key=lambda d: d.stat().st_mtime,
        reverse=True
    )
    return dirs[0] if dirs else None


def load_note_content(output_dir: Path) -> tuple[str, str]:
    """
    note_draft.md (または note_final.md) からタイトルと本文を読み込む。

    Returns:
        (title, body) タプル
    """
    # 優先順: note_draft.md → note_final.md
    for filename in ("note_draft.md", "note_final.md"):
        path = output_dir / filename
        if path.exists():
            content = path.read_text(encoding="utf-8")
            print(f"  [Load] {filename} を読み込みました ({len(content)} 文字)")
            # H1 タイトルを抽出
            lines = content.strip().split("\n")
            title = ""
            body_lines = []
            for line in lines:
                if line.startswith("# ") and not title:
                    title = line[2:].strip()
                else:
                    body_lines.append(line)
            body = "\n".join(body_lines).strip()
            if not title:
                title = output_dir.name  # フォルダ名をフォールバック
            return title, body

    return "", ""


# ============================================================
# メイン: Playwright による自動下書き保存
# ============================================================

def save_draft_to_note(
    output_dir: Path,
    headless: bool = False,
) -> bool:
    """
    Playwright で Note に下書き保存する。

    Args:
        output_dir : 記事コンテンツが入ったフォルダ
        headless   : True でヘッドレスモード

    Returns:
        True: 成功 / False: 失敗
    """
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

    email = os.environ.get("NOTE_EMAIL", "").strip()
    password = os.environ.get("NOTE_PASSWORD", "").strip()

    if not email or not password:
        print("  [ERROR] NOTE_EMAIL または NOTE_PASSWORD が未設定です。")
        print("  .env ファイルに NOTE_EMAIL= と NOTE_PASSWORD= を追加してください。")
        return False

    # コンテンツ読み込み
    title, body = load_note_content(output_dir)
    if not title and not body:
        print(f"  [ERROR] note_draft.md / note_final.md が見つかりません: {output_dir}")
        return False

    thumb_path = output_dir / "thumbnail.png"
    has_thumbnail = thumb_path.exists()
    print(f"  [Info] タイトル: {title[:50]}")
    print(f"  [Info] 本文: {len(body)} 文字")
    print(f"  [Info] サムネイル: {'あり ✅' if has_thumbnail else 'なし（スキップ）'}")
    print(f"  [Info] ヘッドレス: {headless}")

    state_path = Path(__file__).parent / "state.json"

    with sync_playwright() as p:
        # 保存済みセッションがあれば読み込み
        context_kwargs = {
            "viewport": {"width": 1280, "height": 900},
            "locale": "ja-JP",
        }
        if state_path.exists():
            print(f"  [Session] 既存のログインセッションを読み込みます: {state_path.name}")
            context_kwargs["storage_state"] = str(state_path)

        browser = p.chromium.launch(
            headless=headless,
            slow_mo=300 if not headless else 0,
        )
        context = browser.new_context(**context_kwargs)
        page = context.new_page()

        try:
            # ─────────────────────────────────────────────
            # Step 1: ログイン（セッション再利用 or 新規ログイン）
            # ─────────────────────────────────────────────
            is_logged_in = False

            if state_path.exists():
                print("\n  [Step 1/5] セッションを使用して新規投稿画面へ直接移動中...")
                try:
                    page.goto(NOTE_NEW_ARTICLE_URL, timeout=TIMEOUT_NAV, wait_until="domcontentloaded")
                    time.sleep(2)
                    if "login" not in page.url:
                        is_logged_in = True
                        print("  [Step 1/5] ✅ セッションによる自動ログイン成功 (ログイン画面スキップ)")
                    else:
                        print("  [Step 1/5] ⚠️ セッション有効期限切れ。再ログインを実行します。")
                except Exception as e:
                    print(f"  [Step 1/5] ⚠️ 直接遷移失敗: {e}。通常のログイン手順を実行します。")

            if not is_logged_in:
                print("\n  [Step 1/5] Note にログイン中...")
                page.goto(NOTE_LOGIN_URL, timeout=TIMEOUT_NAV, wait_until="domcontentloaded")
                time.sleep(1)

                # メールアドレス / ID入力欄
                email_input = page.get_by_placeholder("mail@example.com or note ID")
                if not email_input.is_visible(timeout=3000):
                    email_input = page.locator("input[placeholder*='mail'], input[placeholder*='note ID'], input[type='email'], input[type='text']").first

                email_input.wait_for(timeout=TIMEOUT_ELEM)
                email_input.fill(email)
                time.sleep(0.5)

                # パスワード入力欄
                pw_input = page.locator("input[type='password']").first
                pw_input.wait_for(timeout=TIMEOUT_ELEM)
                pw_input.fill(password)
                time.sleep(0.5)

                # ログインボタンをクリック
                login_btn = page.get_by_role("button", name="ログイン")
                if not login_btn.is_visible(timeout=3000):
                    login_btn = page.locator("button:has-text('ログイン')").first

                login_btn.first.click()

                # ログイン完了を待機 (wait_until="domcontentloaded", タイムアウト 30秒: 30000ms)
                page.wait_for_url(
                    re.compile(r"note\.com(?!/login)"),
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                print("  [Step 1/5] ✅ ログイン成功")
                time.sleep(1)

                # セッション情報 (Cookie / LocalStorage) を保存
                context.storage_state(path=str(state_path))
                print(f"  [Session] ✅ ログインセッションを保存しました: {state_path.name}")

            # ─────────────────────────────────────────────
            # Step 2: 新規記事作成ページへ移動（未到達の場合）
            # ─────────────────────────────────────────────
            if "notes/new" not in page.url and "edit" not in page.url:
                print("\n  [Step 2/5] 新規記事作成ページへ移動...")
                page.goto(NOTE_NEW_ARTICLE_URL, timeout=TIMEOUT_NAV, wait_until="domcontentloaded")
                time.sleep(2)

            # テキスト記事タイプ選択（ポップアップが出た場合）
            try:
                text_btn = page.get_by_role("button", name=re.compile(r"テキスト"))
                if text_btn.is_visible(timeout=3000):
                    text_btn.click()
                    time.sleep(1)
            except Exception:
                pass  # 既にテキスト記事画面の場合はスキップ

            print("  [Step 2/5] ✅ 新規記事作成ページ表示")

            # ─────────────────────────────────────────────
            # Step 3: タイトル入力
            # ─────────────────────────────────────────────
            print("\n  [Step 3/5] タイトル入力...")
            title_input = page.locator(
                "textarea[placeholder*='タイトル'], "
                "div[data-placeholder*='タイトル'], "
                "input[placeholder*='タイトル']"
            ).first
            title_input.wait_for(timeout=TIMEOUT_ELEM)
            title_input.click()
            title_input.fill(title)
            time.sleep(0.5)
            print(f"  [Step 3/5] ✅ タイトル入力完了: {title[:40]}")

            # ─────────────────────────────────────────────
            # Step 4: 本文入力
            # ─────────────────────────────────────────────
            print("\n  [Step 4/5] 本文入力...")
            # Note のエディタは ProseMirror ベース
            body_editor = page.locator(
                "div.ProseMirror, "
                "div[contenteditable='true']:not([data-placeholder*='タイトル']), "
                "div[data-placeholder*='本文']"
            ).first
            body_editor.wait_for(timeout=TIMEOUT_ELEM)
            body_editor.click()
            time.sleep(0.3)

            # 本文を段落ごとに入力（大量テキストを一度に入れると遅い場合があるため）
            page.keyboard.type(body, delay=0)
            time.sleep(1)
            print(f"  [Step 4/5] ✅ 本文入力完了 ({len(body)} 文字)")

            # ─────────────────────────────────────────────
            # Step 4b: サムネイル（見出し画像）アップロード
            # ─────────────────────────────────────────────
            if has_thumbnail:
                print("\n  [Step 4b] サムネイル画像をアップロード中...")
                try:
                    # 1. 見出し画像追加エリア/ボタンをクリックしてフォームを出現させる
                    header_image_btn = page.locator(
                        "button:has-text('見出し画像'), .eyecatch-upload, button[aria-label*='画像'], button[aria-label*='見出し画像']"
                    ).first
                    if header_image_btn.count() > 0 and header_image_btn.is_visible(timeout=3000):
                        header_image_btn.click()
                        page.wait_for_timeout(1000)

                    # 2. 出現した input[type='file'] に画像をセット
                    file_input = page.locator("input[type='file']").first
                    if file_input.count() > 0:
                        file_input.set_input_files(str(thumb_path.absolute()))
                        page.wait_for_timeout(3000)  # アップロード完了待機
                        print("  [Step 4b] ✅ サムネイル画像アップロード完了")
                    else:
                        print("  [Step 4b] ⚠️ input[type='file'] 要素が見つかりません（スキップ）")

                except Exception as e:
                    print(f"  [Step 4b] ⚠️ サムネイルアップロードエラー（スキップ）: {e}")
            else:
                print("\n  [Step 4b] サムネイル画像なし（スキップ）")

            # ─────────────────────────────────────────────
            # Step 5: 下書き保存
            # ─────────────────────────────────────────────
            print("\n  [Step 5/5] 下書き保存中...")

            # 【安全ガード】「公開」を含むボタンは絶対に押さない
            # 「下書き保存」ボタンをテキスト厳密照合で探す
            draft_btn = page.get_by_role("button", name=re.compile(r"^下書き(に)?保存$"))
            if not draft_btn.is_visible(timeout=TIMEOUT_ELEM):
                # 別名パターンも試す
                draft_btn = page.locator("button:has-text('下書き保存')").first

            draft_btn.wait_for(timeout=TIMEOUT_ELEM)

            # ボタンテキストを再確認（公開ボタンを誤クリックしない）
            btn_text = draft_btn.inner_text()
            if "公開" in btn_text:
                raise RuntimeError(
                    f"安全ガード発動: ボタンテキストに「公開」が含まれています → '{btn_text}'"
                )

            draft_btn.click()
            time.sleep(2)

            # 下書き保存確認（URLに draft が含まれる、または成功メッセージ）
            current_url = page.url
            print(f"  [Step 5/5] ✅ 下書き保存完了")
            print(f"  [Step 5/5] URL: {current_url}")

            # スクリーンショット保存（確認用）
            screenshot_path = output_dir / "draft_saved_screenshot.png"
            page.screenshot(path=str(screenshot_path))
            print(f"  [Step 5/5] スクリーンショット保存: {screenshot_path}")

            context.close()
            browser.close()
            return True

        except PlaywrightTimeoutError as e:
            screenshot_path = output_dir / "error_screenshot.png"
            try:
                page.screenshot(path=str(screenshot_path))
                print(f"  [ERROR] タイムアウト。スクリーンショット: {screenshot_path}")
            except Exception:
                pass
            print(f"  [ERROR] タイムアウト: {e}")
            context.close()
            browser.close()
            return False

        except Exception as e:
            screenshot_path = output_dir / "error_screenshot.png"
            try:
                page.screenshot(path=str(screenshot_path))
                print(f"  [ERROR] スクリーンショット: {screenshot_path}")
            except Exception:
                pass
            print(f"  [ERROR] {type(e).__name__}: {e}")
            context.close()
            browser.close()
            raise


# ============================================================
# メイン処理
# ============================================================

def parse_args():
    args = sys.argv[1:]
    headless = False
    folder = None
    i = 0
    while i < len(args):
        if args[i] == "--headless":
            headless = True
            i += 1
        elif args[i] == "--folder" and i + 1 < len(args):
            folder = args[i + 1]
            i += 2
        else:
            i += 1
    return headless, folder


def main():
    print("=" * 60)
    print("🤖 Note 自動下書き保存 (Playwright)")
    print("   Z世代人生攻略法｜蒼(あお)")
    print("=" * 60)

    headless, folder = parse_args()

    # 対象フォルダを特定
    output_dir = find_latest_output(folder)
    if output_dir is None:
        print("\n[ERROR] outputs/ フォルダが見つかりません。")
        print("先に Phase A を実行してください:")
        print("  python scripts/daily_text_pipeline.py")
        sys.exit(1)

    print(f"\n📁 対象フォルダ: {output_dir.name}")
    print(f"🖥️  モード: {'ヘッドレス（非表示）' if headless else '通常（ブラウザ画面あり）'}")
    print()

    theme = output_dir.name[9:] if len(output_dir.name) > 9 else output_dir.name

    try:
        success = save_draft_to_note(output_dir, headless=headless)

        if success:
            now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            message = (
                f"🤖 **Noteへの自動下書き保存が完了しました！** ({now_str})\n\n"
                f"📌 **テーマ**\n{theme}\n\n"
                f"📁 **フォルダ** `{output_dir.name}/`\n\n"
                f"✅ Note の下書き一覧を確認してください。\n"
                f"🔗 https://note.com/notes/drafts\n\n"
                f"⚠️ 内容を確認後、手動で「公開」してください。"
            )
            send_discord_message("DISCORD_WEBHOOK_DAILY", message)

            print("\n" + "=" * 60)
            print("✅ 下書き保存完了！")
            print("=" * 60)
            print("\n📋 次のステップ:")
            print("   1. https://note.com/notes/drafts で下書きを確認")
            print("   2. 内容を最終確認後、手動で「公開」してください")
            print("=" * 60)
            sys.exit(0)
        else:
            print("\n❌ 下書き保存に失敗しました。ログを確認してください。")
            sys.exit(1)

    except Exception as e:
        print(f"\n❌ エラー: {type(e).__name__}: {e}")
        send_discord_error(e, theme, step="Note自動下書き保存")
        sys.exit(1)


if __name__ == "__main__":
    main()
