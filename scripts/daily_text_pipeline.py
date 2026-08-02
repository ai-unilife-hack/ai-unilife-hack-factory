"""
平日モード: Note初稿 & Xスレッド投稿文生成パイプライン
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    平日の軽量コンテンツ生成を担う。動画台本は生成せず、
    Note記事初稿と Xスレッド投稿文のみを2フェーズで生成する。

    [Phase A] Note初稿生成（step1相当）
        → note_draft.md / thumbnail_prompt.txt を生成
        → Discord (#daily-report) に Phase A 完了通知

    ▼ 人間作業 ▼
        note_draft.md を確認・修正して Note に投稿
        修正後の確定稿を note_final.md として同フォルダに保存

    [Phase B] X投稿文生成 + 差分学習（step2 の X 部分のみ）
        → x_post.txt を生成（video_script.txt はスキップ）
        → note_draft.md vs note_final.md の差分学習 → learnings.json 更新
        → Discord (#daily-report) に Phase B 完了通知

実行方法:
    # Phase A: Note初稿生成（初回）
    python scripts/daily_text_pipeline.py
    python scripts/daily_text_pipeline.py "テーマ名"

    # Phase B: X投稿文生成（note_final.md 保存後）
    python scripts/daily_text_pipeline.py --phase-b
    python scripts/daily_text_pipeline.py --phase-b "テーマ名"

    # note_final.md が存在する場合は自動判定して Phase B を実行
    python scripts/daily_text_pipeline.py --auto
    python scripts/daily_text_pipeline.py --auto "テーマ名"
"""

import sys
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

# 共通ヘルパーをインポート
sys.path.insert(0, str(Path(__file__).parent))
from generate_content import (
    PERSONA_PROFILE,
    TEST_THEME,
    get_output_dir,
    find_latest_output_dir,
    get_anthropic_client,
    call_claude,
    extract_section,
    send_discord_message,
    send_discord_error,
    load_learnings,
    save_learnings,
)
from generate_thumbnail import generate_thumbnail


# ============================================================
# 黄金構成ルール ローダー
# ============================================================

def load_fixed_composition_rules() -> str:
    """
    learnings.json から type='FIXED_RULE' のルールを読み込み、
    プロンプトに埋め込む形式の文字列として返す。
    """
    learnings = load_learnings()
    fixed_rules = [
        r for r in learnings.get("writing_rules", [])
        if r.get("type") == "FIXED_RULE"
    ]
    if not fixed_rules:
        return ""

    lines = ["\n【⚠️ 必須制約: Note執筆・黄金構成ルール（絶対に守ること）】"]
    for rule in fixed_rules:
        r = rule.get("rules", {})

        # --- 禁止表現 ---
        if "forbidden_instruction" in r:
            lines.append(f"\n🚫 【絶対禁止事項】\n  {r['forbidden_instruction']}")

        # --- 導入フロー ---
        flow = r.get("article_flow", {})
        lines.append("\n■ 導入から本文への構成フロー（順番厳守）")
        for step in flow.get("steps", []):
            lines.append(f"  Step {step['step']}: 【{step['name']}】")
            lines.append(f"    → {step['instruction']}")
            if "required_template" in step:
                lines.append(f"    テンプレート: {step['required_template']}")
            if "note" in step:
                lines.append(f"    補足: {step['note']}")

        # --- 末尾フォーマット ---
        ending = r.get("article_ending", {})
        lines.append("\n■ 記事末尾（結び・格言・ハッシュタグ）フォーマット（順番厳守）")
        for el in ending.get("required_elements", []):
            lines.append(f"  {el['order']}. 【{el['element']}】: {el['instruction']}")
            if "required_string" in el:
                lines.append(f"    必須文字列: `{el['required_string']}`")
            if "required_format" in el:
                lines.append(f"    フォーマット:\n{el['required_format']}")
            if "example" in el:
                lines.append(f"    例:\n{el['example']}")

    lines.append("\n上記の黄金構成ルールはすべて必須です。一つも省略せず、指示通り出力してください。")
    return "\n".join(lines)


# ============================================================
# プロンプト定義 (Phase A)
# ============================================================

def build_phase_a_prompt(theme: str) -> str:
    # learnings.json から黄金構成ルール（FIXED_RULE）を動的ロード
    fixed_rules_block = load_fixed_composition_rules()

    return f"""
{PERSONA_PROFILE}
{fixed_rules_block}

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

構成（上記の黄金構成ルールを最優先で守り、以下の順序で執筆すること）:
- タイトル（H1）
- 【導入（共感パート）】(200〜300字): 大学生のリアルな課題・失敗体験から入る
- 【自己紹介・前置き】: 導入の直後に必ず指定テンプレート（`お疲れ様です。蒼（あお）と申します。...`）で自己紹介を入れる
- 【劇的変化パート】(200〜300字): 蒼が実際にAIを使って変わった体験談。数字を使って説得力を持たせる
- 【目次見出し】: 見出しタイトルは必ず `■ ここで私が伝えたいこと`（または `ここで私が伝えたいこと`）とし、主要ポイントを箇条書きで示す
- 【本題・実践プロンプト】: 実際に使ったプロンプト全文（コピペ可能なコードブロックで掲載）
- 【使い方のコツ】: 蒼流・使い方のコツ3選（具体的なTips・事例）
- 【まとめ】: 読者への応援メッセージ
- 【記事末尾フォーマット】: まとめの直後に、必ず以下の順序で記載する
  ---
  蒼

  "[英語名言]"
  「[日本語訳]」
  — [著者英語表記] （[著者カタカナ表記]）

  #[テーマに関連するハッシュタグ5〜8個] (例: #大学生 #大学生活 #就活 #AI活用 #プロンプト)

  **蒼（あお）**
  大学生活の時短・就活・副業・資格勉強法・資産形成術を発信中。

  ▶ 蒼の公式SNS・まとめリンク集
  ・lit.link (リンク集約): https://lit.link/ai_unilife_hack
  ・X (旧Twitter): https://x.com/ai_unilife_hack
  ・YouTube: https://www.youtube.com/@ai_unilife_hack
  ・Instagram: https://www.instagram.com/ai_unilife_hack/
  ・TikTok: https://www.tiktok.com/@ai_unilife_hack
  ・Noteトップ: https://note.com/ai_unilife_hack

⚠️ **厳禁注意**: 記事本文中に `【無料公開パート】` や `【有料公開パート】` などのラベル文字列を出力しないでください。

文体・トーン:
- 一人称「私」、丁寧語・敬語ベースだが Z世代らしい柔らかさ
- 「私自身が実際に使ってみた」という等身大のリアリティ
- 具体的な数字・プロンプト例を含める

#### 2. サムネイル生成プロンプト (Ideogram / fal.ai 向け 英語)

以下を含めてください:
- スタイル: モダン・クリーン・Z世代向け
- テキストオーバーレイ候補: テーマに合わせた日本語キャッチコピー（20字以内）
- カラーパレット（例: deep blue gradient, accent neon green）
- 構図の指示（例: bold typography center）
- ネガティブプロンプト

以上、2種類すべてを指定の区切り文字を使って出力してください。
"""


# ============================================================
# プロンプト定義 (Phase B)
# ============================================================

def build_phase_b_x_prompt(theme: str, note_final_text: str) -> str:
    return f"""
{PERSONA_PROFILE}

---

今回のテーマ: 「{theme}」

以下の確定済みNote記事を読み込み、この内容に **矛盾しない** Xスレッド投稿文を生成してください。
確定稿の内容・数字・エピソードをそのまま活用してください（勝手に変えないこと）。

【確定済みNote記事（note_final.md）】
{note_final_text}

---

出力は必ず下記の区切り文字を含む形式を守ってください。

==========
【X_POST_1_START】
（ここにXポスト1: メイン投稿を書く）
【X_POST_1_END】
==========
【X_POST_2_START】
（ここにXポスト2: 解説・ノウハウ投稿を書く）
【X_POST_2_END】
==========
【X_POST_3_START】
（ここにXポスト3: 導線投稿を書く）
【X_POST_3_END】
==========

---

### Xスレッド投稿文 仕様（3ポスト構成）

**ポスト1: メイン投稿**
- インプレッションを最大化する強いフックと問題提起
- 「えっ、そんなこと可能なの？」と思わせる冒頭文
- 数字・対比・驚きを使って止まらせる
- ハッシュタグ2〜3個を末尾に（#AI活用 #大学生 #Claude 等）
- 「続きはリプ欄へ↓」等でスレッドへの誘導を入れる
- 【厳守】改行・スペース・ハッシュタグをすべて含めた全文が **全角130文字以内** であること
  - 全角1文字＝1、半角1文字＝1 としてカウントする
  - 130文字を超える場合は、意味を損なわない範囲で本文を削り要約してから出力すること
  - 出力前に必ず自分で文字数を数えて確認すること

**ポスト2: 解説・ノウハウ (リプライ1)**
- 具体的で役立つノウハウを箇条書きで解説
- コピペしやすいプロンプト例や手順を入れる

**ポスト3: 導線投稿 (リプライ2)**
- 「続きやコピペ用プロンプトはNoteで公開中👇」という誘導文
- Note URL プレースホルダー: [NOTE_URL]
- ※リンクはインプレッション低下防止のためこの3ポスト目のみに含める

以上、指定の区切り文字を使って出力してください。
"""


def build_learning_prompt(theme: str, draft_text: str, final_text: str) -> str:
    return f"""
あなたは文章編集の専門家です。
以下の「AI生成初稿」と「人間（蒼）による修正後の確定稿」を比較・分析してください。

テーマ: 「{theme}」

【AI生成初稿 (note_draft.md)】
{draft_text}

【人間修正後の確定稿 (note_final.md)】
{final_text}

上記2つを比較し、以下の形式のJSONのみを出力してください（説明文は不要）。

{{
  "ng_expressions": ["削除・変更されたAI特有の表現（文字列リスト）"],
  "added_humanness": ["追加された人間味・個性・エピソード（文字列リスト）"],
  "corrections": [
    {{"before": "初稿の表現", "after": "修正後の表現", "reason": "修正意図（推定）"}}
  ],
  "summary": "蒼の文章スタイル・修正傾向の総括（200字程度）"
}}

JSONのみ出力してください。
"""


# ============================================================
# Phase A: Note初稿生成
# ============================================================

def run_phase_a(theme: str) -> Path:
    """Phase A: Note初稿 & サムネイルプロンプト生成"""
    print("\n" + "─" * 50)
    print("📝 Phase A: Note初稿 & サムネイルプロンプト生成")
    print("─" * 50)

    client = get_anthropic_client()
    print(f"  [Claude] テーマ: {theme}")
    print(f"  [Claude] 生成中...")

    raw_text = call_claude(client, build_phase_a_prompt(theme), max_tokens=4096)

    note_draft = extract_section(raw_text, "【NOTE_DRAFT_START】", "【NOTE_DRAFT_END】")
    thumbnail_prompt = extract_section(raw_text, "【THUMBNAIL_PROMPT_START】", "【THUMBNAIL_PROMPT_END】")

    if not note_draft and not thumbnail_prompt:
        print("  [WARN] セクション抽出失敗。生テキストを note_draft.md に保存します。")
        note_draft = raw_text
        thumbnail_prompt = "（抽出失敗 - 再実行してください）"

    # 保存
    output_dir = get_output_dir(theme)
    output_dir.mkdir(parents=True, exist_ok=True)

    note_path = output_dir / "note_draft.md"
    note_path.write_text(note_draft or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {note_path}")

    thumb_prompt_path = output_dir / "thumbnail_prompt.txt"
    thumb_prompt_path.write_text(thumbnail_prompt or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {thumb_prompt_path}")

    # ─────────────────────────────────────────
    # Gemini API でサムネイル画像を自動生成
    # ─────────────────────────────────────────
    print("\n  [Thumbnail] Gemini サムネイル画像生成を開始...")
    thumb_image_path = generate_thumbnail(theme, output_dir)
    thumb_status = (
        f"🖼️ `thumbnail.png` 生成済み ✅"
        if thumb_image_path
        else "🖼️ `thumbnail.png` スキップ（GEMINI_API_KEY 未設定 or エラー）"
    )

    # Discord通知
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    draft_preview = "\n".join((note_draft or "").split("\n")[:5])
    message = (
        f"📝 **【平日モード】Phase A: Note初稿の生成完了** ({now_str})\n\n"
        f"📌 **テーマ**\n{theme}\n\n"
        f"📁 **保存先** `{output_dir.name}/`\n"
        f"　`note_draft.md` / `thumbnail_prompt.txt`\n"
        f"　{thumb_status}\n\n"
        f"```\n{draft_preview[:300]}\n```\n\n"
        f"⏭️ **次のステップ**\n"
        f"1. `note_draft.md` を確認・修正して Note に投稿\n"
        f"2. 確定稿を `note_final.md` として同フォルダに保存\n"
        f"3. `python scripts/daily_text_pipeline.py --phase-b` を実行\n"
        f"4. `python scripts/save_note_draft_playwright.py` で自動下書き保存も可能"
    )
    send_discord_message("DISCORD_WEBHOOK_DAILY", message)

    print(f"\n✅ Phase A 完了: {output_dir}")
    return output_dir


# ============================================================
# Phase B: X投稿文生成 + 差分学習
# ============================================================

def run_phase_b(theme: str, folder: str = None):
    """Phase B: 確定稿から X投稿文生成 + 差分学習"""
    print("\n" + "─" * 50)
    print("🐦 Phase B: X投稿文生成 + 修正ルール学習")
    print("─" * 50)

    # output_dir を特定
    if folder:
        # --folder で直接指定された場合はそのフォルダを使用
        project_root = Path(__file__).parent.parent
        output_dir = project_root / "outputs" / folder
        if not output_dir.exists():
            print(f"  [ERROR] 指定フォルダ '{folder}' が見つかりません: {output_dir}")
            sys.exit(1)
        print(f"  -> フォルダ直接指定: {output_dir.name}")
    else:
        output_dir = find_latest_output_dir(theme)
        if output_dir is None:
            print(f"  [ERROR] テーマ '{theme}' の出力フォルダが見つかりません。Phase A を先に実行してください。")
            sys.exit(1)

    # note_final.md > note_draft.md の順でテキストを確定読み込み
    final_path = output_dir / "note_final.md"
    draft_path = output_dir / "note_draft.md"
    
    note_final_text = None
    if final_path.exists():
        note_final_text = final_path.read_text(encoding="utf-8")
        print(f"  -> note_final.md を読み込みました ({len(note_final_text)} 文字)")
    elif draft_path.exists():
        note_final_text = draft_path.read_text(encoding="utf-8")
        print(f"  [Fallback] note_final.md 未検出のため、note_draft.md を読み込みました ({len(note_final_text)} 文字)")
    else:
        print(f"  [ERROR] note_final.md / note_draft.md が見つかりません: {output_dir}")
        sys.exit(1)

    note_draft_text = None
    if draft_path.exists():
        note_draft_text = draft_path.read_text(encoding="utf-8")
        print(f"  -> note_draft.md (差分比較用) 読み込み完了 ({len(note_draft_text)} 文字)")
    else:
        print("  [WARN] note_draft.md が見つかりません。差分学習はスキップします。")

    client = get_anthropic_client()

    # X投稿文生成
    print("\n  [1/3] X投稿文を生成中...")
    raw_text = call_claude(client, build_phase_b_x_prompt(theme, note_final_text), max_tokens=3000)

    x_post_1 = extract_section(raw_text, "【X_POST_1_START】", "【X_POST_1_END】")
    x_post_2 = extract_section(raw_text, "【X_POST_2_START】", "【X_POST_2_END】")
    x_post_3 = extract_section(raw_text, "【X_POST_3_START】", "【X_POST_3_END】")

    if x_post_1 or x_post_2 or x_post_3:
        x_post_combined = (
            "===== ポスト1: メイン投稿 =====\n"
            f"{x_post_1}\n\n"
            "===== ポスト2: 解説・ノウハウ (リプライ1) =====\n"
            f"{x_post_2}\n\n"
            "===== ポスト3: 導線・リンク (リプライ2) =====\n"
            f"{x_post_3}"
        )
    else:
        x_post_combined = raw_text  # フォールバック
        print("  [WARN] Xポストセクション抽出失敗。生テキストを保存します。")

    x_path = output_dir / "x_post.txt"
    x_path.write_text(x_post_combined, encoding="utf-8")
    print(f"  [Save] {x_path}")

    # 差分学習
    new_rule = None
    if note_draft_text:
        print("\n  [2/3] 差分分析 & 修正ルール学習中...")
        try:
            raw_json = call_claude(
                client,
                build_learning_prompt(theme, note_draft_text, note_final_text),
                max_tokens=2048,
                model="claude-haiku-4-5-20251001"
            )
            json_text = raw_json.strip()
            if "```" in json_text:
                m = re.search(r"```(?:json)?\s*(.*?)\s*```", json_text, re.DOTALL)
                if m:
                    json_text = m.group(1)

            analysis = json.loads(json_text)
            learnings = load_learnings()
            rule_id = f"rule_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            new_rule = {
                "id": rule_id,
                "extracted_at": datetime.now().isoformat(),
                "theme": theme,
                "source_dir": output_dir.name,
                "ng_expressions": analysis.get("ng_expressions", []),
                "added_humanness": analysis.get("added_humanness", []),
                "corrections": analysis.get("corrections", []),
                "summary": analysis.get("summary", ""),
            }
            learnings["writing_rules"].append(new_rule)
            save_learnings(learnings)
            print(f"  [学習] ルール追加 ({rule_id}) | NG: {len(new_rule['ng_expressions'])}件 "
                  f"/ 人間味: {len(new_rule['added_humanness'])}件 "
                  f"/ 修正パターン: {len(new_rule['corrections'])}件")
        except Exception as e:
            print(f"  [WARN] 差分学習エラー: {e}")

    # Discord通知
    print("\n  [3/3] Discord に完了通知を送信中...")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    x_preview = x_post_1[:250] if x_post_1 else x_post_combined[:250]
    learning_line = (
        f"📚 学習完了 (ID: `{new_rule['id']}`) | "
        f"NG: {len(new_rule['ng_expressions'])}件 / "
        f"人間味: {len(new_rule['added_humanness'])}件"
        if new_rule else "⚠️ 差分学習: スキップ"
    )

    message = (
        f"🐦 **【平日モード】Phase B: X投稿文の作成完了** ({now_str})\n\n"
        f"📌 **テーマ**\n{theme}\n\n"
        f"📁 **保存先** `{output_dir.name}/`\n"
        f"　`x_post.txt` ✅ | `video_script.txt` ⏭️（日曜日神回モードで生成）\n\n"
        f"🐦 **Xポスト1 プレビュー**\n```\n{x_preview}\n```\n\n"
        f"{learning_line}\n\n"
        f"🎉 **平日パイプライン完了！** X 投稿をお忘れなく。"
    )
    send_discord_message("DISCORD_WEBHOOK_DAILY", message)

    print(f"\n✅ Phase B 完了: {output_dir}")
    return output_dir


# ============================================================
# メイン処理
# ============================================================

def parse_args():
    """引数を解析して (phase, theme, auto, folder) を返す"""
    args = sys.argv[1:]

    phase = "a"  # デフォルト
    theme = TEST_THEME
    auto = False
    folder = None

    i = 0
    while i < len(args):
        if args[i] == "--phase-b":
            phase = "b"
            i += 1
        elif args[i] == "--auto":
            auto = True
            i += 1
        elif args[i] == "--folder" and i + 1 < len(args):
            folder = args[i + 1]
            i += 2
        elif not args[i].startswith("--"):
            theme = args[i]
            i += 1
        else:
            i += 1

    return phase, theme, auto, folder


def main():
    print("=" * 60)
    print("📅 平日モード: Note & X コンテンツ生成パイプライン")
    print(f"   ペルソナ: 蒼(あお) | モデル: claude-sonnet-5 (創作) / claude-haiku-4-5-20251001 (抽出)")
    print("=" * 60)

    phase, theme, auto, folder = parse_args()
    print(f"\n対象テーマ: {theme if not folder else '（--folder 指定）'}")
    if folder:
        print(f"フォルダ直接指定: {folder}")

    # --auto: note_final.md の有無で自動判定
    if auto:
        output_dir = find_latest_output_dir(theme)
        if output_dir and (output_dir / "note_final.md").exists():
            print("  [Auto] note_final.md を検出 → Phase B を実行します")
            phase = "b"
        else:
            print("  [Auto] note_final.md が未存在 → Phase A を実行します")
            phase = "a"

    print(f"実行フェーズ: Phase {'A (Note初稿生成)' if phase == 'a' else 'B (X投稿文生成)'}\n")

    try:
        if phase == "a":
            output_dir = run_phase_a(theme)
            print("\n" + "=" * 60)
            print("✅ Phase A 完了！")
            print("=" * 60)
            print("\n📋 次のステップ:")
            print("   1. note_draft.md を確認・修正して Note に投稿")
            print("   2. 修正後の確定稿を note_final.md として同フォルダに保存")
            print("   3. python scripts/daily_text_pipeline.py --phase-b を実行")
            print("=" * 60)
        else:
            output_dir = run_phase_b(theme, folder=folder)
            print("\n" + "=" * 60)
            print("✅ Phase B 完了！平日パイプライン終了。")
            print("=" * 60)
            print(f"\n📁 出力: {output_dir}")
            print("   x_post.txt が生成されました。X への投稿をお忘れなく。")
            print("\n💡 今週末は weekly_best_video_pipeline.py で神回動画を生成！")
            print("=" * 60)

        sys.exit(0)

    except SystemExit:
        raise
    except Exception as e:
        print(f"\n❌ エラー: {type(e).__name__}: {e}")
        send_discord_error(e, theme, step=f"平日モード Phase {'A' if phase == 'a' else 'B'}")
        sys.exit(1)


if __name__ == "__main__":
    main()
