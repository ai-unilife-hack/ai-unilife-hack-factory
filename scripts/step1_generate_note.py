"""
Step 1: Note記事初稿 & サムネイルプロンプト生成スクリプト
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    入力テーマから Claude 3.5 Sonnet を使って以下を生成・保存する:
      - outputs/YYYYMMDD_テーマ/note_draft.md   ... Note記事初稿 (Markdown)
      - outputs/YYYYMMDD_テーマ/thumbnail_prompt.txt ... サムネイル用プロンプト

    生成完了後、Discord (#daily-report) に「Step 1: Note初稿の生成完了」を通知する。

実行方法:
    python scripts/step1_generate_note.py
    python scripts/step1_generate_note.py "カスタムテーマ"  # テーマ引数指定
"""

import sys
from datetime import datetime
from pathlib import Path

# 共通ヘルパーをインポート
sys.path.insert(0, str(Path(__file__).parent))
from generate_content import (
    PERSONA_PROFILE,
    TEST_THEME,
    get_output_dir,
    get_anthropic_client,
    call_claude,
    extract_section,
    send_discord_message,
    send_discord_error,
)


# ============================================================
# プロンプト定義
# ============================================================

def build_step1_prompt(theme: str) -> str:
    return f"""
{PERSONA_PROFILE}

---

今回のテーマ: 「{theme}」

上記テーマで、以下の2種類のコンテンツを **一度に** 生成してください。
出力は必ず下記の区切り文字を含む形式を守ってください。

==========
【NOTE_DRAFT_START】
（ここにNote記事初稿のMarkdownを書く）
【NOTE_DRAFT_END】
==========
【THUMBNAIL_PROMPT_START】
（ここにサムネイル生成プロンプトを書く）
【THUMBNAIL_PROMPT_END】
==========

---

### コンテンツ仕様

#### 1. Note記事初稿 (Markdown形式)

構成:
- タイトル（H1）
- 【無料公開パート】
  - 共感パート (200〜300字): 読者の悩みに徹底共感する
  - 劇的変化パート (200〜300字): 蒼が実際にAIを使って変わった体験談。数字を使って説得力を持たせる
  - 目次: 有料パートの内容を箇条書きで示す（読者の期待を高める）
- 【有料公開パート】
  - 実際に使ったプロンプト全文: コピペ可能なプロンプトを掲載
  - 蒼流・使い方のコツ3選: 実践的なTipsを3つ。具体例を含める
  - まとめ: 読者への応援メッセージ

文体・トーン:
- 一人称「私」
- 丁寧語・敬語ベースだが堅すぎず、Z世代らしい柔らかさ
- 「私自身が実際に使ってみた」という等身大のリアリティ
- 「読者が自分でもできる」と思えるよう、具体的な数字・プロンプト例を含める

#### 2. サムネイル生成プロンプト (Ideogram / fal.ai 向け)

以下の要素を含む英語プロンプトを生成してください:
- スタイル: モダン・クリーン・Z世代向け
- テキストオーバーレイ候補: テーマに合わせた日本語キャッチコピー（20字以内）
- カラーパレット: 指定（例: deep blue gradient, accent neon green）
- 構図の指示: （例: bold typography center, clean white background）
- ネガティブプロンプト: 含めてはいけない要素

以上、2種類すべてを、指定の区切り文字を使って出力してください。
"""


# ============================================================
# コンテンツ生成・保存
# ============================================================

def generate_note_draft(theme: str) -> dict:
    """Claude API で Note初稿とサムネイルプロンプトを生成する"""
    client = get_anthropic_client()
    print(f"  [Claude] テーマ: {theme}")
    print(f"  [Claude] Note初稿 & サムネイルプロンプトを生成中...")

    raw_text = call_claude(client, build_step1_prompt(theme), max_tokens=4096)

    note_draft = extract_section(raw_text, "【NOTE_DRAFT_START】", "【NOTE_DRAFT_END】")
    thumbnail_prompt = extract_section(raw_text, "【THUMBNAIL_PROMPT_START】", "【THUMBNAIL_PROMPT_END】")

    # フォールバック: セクション抽出失敗時は生テキストを note_draft に
    if not note_draft and not thumbnail_prompt:
        print("  [WARN] セクション抽出に失敗しました。生テキストを note_draft.md に保存します。")
        note_draft = raw_text
        thumbnail_prompt = "（抽出失敗 - 再実行してください）"

    if not note_draft:
        print("  [WARN] NOTE_DRAFT セクションが見つかりませんでした。")
    if not thumbnail_prompt:
        print("  [WARN] THUMBNAIL_PROMPT セクションが見つかりませんでした。")

    return {
        "note_draft": note_draft,
        "thumbnail_prompt": thumbnail_prompt,
    }


def save_step1_outputs(theme: str, content: dict) -> Path:
    """生成コンテンツを outputs/YYYYMMDD_テーマ/ に保存する"""
    output_dir = get_output_dir(theme)
    output_dir.mkdir(parents=True, exist_ok=True)

    # note_draft.md
    note_path = output_dir / "note_draft.md"
    note_path.write_text(content["note_draft"] or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {note_path}")

    # thumbnail_prompt.txt
    thumb_path = output_dir / "thumbnail_prompt.txt"
    thumb_path.write_text(content["thumbnail_prompt"] or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {thumb_path}")

    return output_dir


# ============================================================
# Discord 通知
# ============================================================

def send_step1_completion(content: dict, output_dir: Path, theme: str):
    """Step 1 完了通知を Discord (#daily-report) へ送信する"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Note初稿の冒頭プレビュー（最初の5行）
    draft_lines = (content["note_draft"] or "").split("\n")
    draft_preview = "\n".join(draft_lines[:5])
    if len(draft_lines) > 5:
        draft_preview += "\n..."

    # サムネイルプロンプトのプレビュー（最初の3行）
    thumb_lines = (content["thumbnail_prompt"] or "").split("\n")
    thumb_preview = "\n".join(thumb_lines[:3])
    if len(thumb_lines) > 3:
        thumb_preview += "\n..."

    message = (
        f"✅ **Step 1: Note初稿の生成完了** ({now_str})\n\n"
        f"📌 **テーマ**\n{theme}\n\n"
        f"📁 **保存先** `{output_dir.name}/`\n"
        f"　`note_draft.md` / `thumbnail_prompt.txt`\n\n"
        f"---\n"
        f"📝 **Note初稿プレビュー（冒頭）**\n```\n{draft_preview[:300]}\n```\n\n"
        f"🖼️ **サムネイルプロンプトプレビュー**\n```\n{thumb_preview[:200]}\n```\n\n"
        f"---\n"
        f"⏭️ **次のステップ**\n"
        f"1. `note_draft.md` を確認・修正して Note に投稿\n"
        f"2. 修正後の確定稿を `note_final.md` として同フォルダに保存\n"
        f"3. `python scripts/step2_generate_social.py` を実行"
    )

    send_discord_message("DISCORD_WEBHOOK_DAILY", message)


# ============================================================
# メイン処理
# ============================================================

def main():
    print("=" * 60)
    print("Step 1: Note記事初稿 & サムネイルプロンプト生成")
    print(f"ペルソナ: 蒼(あお) | モデル: claude-sonnet-5")
    print("=" * 60)

    # テーマ: コマンドライン引数 or TEST_THEME
    theme = sys.argv[1] if len(sys.argv) > 1 else TEST_THEME
    print(f"\n対象テーマ: {theme}\n")

    try:
        # Step 1-1: コンテンツ生成
        print("[1/3] Claude API でNote初稿を生成中...")
        content = generate_note_draft(theme)

        # Step 1-2: ファイル保存
        print("\n[2/3] outputs/ フォルダへ保存中...")
        output_dir = save_step1_outputs(theme, content)
        print(f"  -> 保存完了: {output_dir}")

        # Step 1-3: Discord 完了通知
        print("\n[3/3] Discord (#daily-report) へ完了通知を送信中...")
        send_step1_completion(content, output_dir, theme)

        print("\n" + "=" * 60)
        print("✅ Step 1 完了！")
        print("=" * 60)
        print(f"\n📁 出力フォルダ: {output_dir}")
        print("   生成ファイル: note_draft.md / thumbnail_prompt.txt")
        print("\n📋 次のステップ:")
        print("   1. note_draft.md を確認・修正して Note に投稿")
        print("   2. 修正後の確定稿を note_final.md として同フォルダに保存")
        print("   3. python scripts/step2_generate_social.py を実行")
        print("=" * 60)

        sys.exit(0)

    except Exception as e:
        print(f"\n❌ エラーが発生しました: {type(e).__name__}: {e}")
        send_discord_error(e, theme, step="Step 1")
        sys.exit(1)


if __name__ == "__main__":
    main()
