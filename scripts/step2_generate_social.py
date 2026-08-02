"""
Step 2: X投稿文・動画台本生成 & 人間修正ルール自動学習スクリプト
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    人間がNote投稿後に保存した確定稿 (note_final.md) を読み込み、
    以下を実行する:

    1. 確定稿に基づく Xスレッド投稿文 (x_post.txt) の生成
    2. 確定稿に基づく 60秒ショート動画台本 (video_script.txt) の生成
    3. note_draft.md vs note_final.md の差分をClaudeに分析させ、
       「人間（蒼）の文章修正ルール」を抽出 → learnings.json に保存
    4. Discord (#daily-report) に Step 2 完了通知

前提条件:
    - Step 1 が完了し、outputs/YYYYMMDD_テーマ/ フォルダが存在すること
    - 人間が修正後の確定稿を note_final.md として同フォルダに保存済みであること

実行方法:
    python scripts/step2_generate_social.py
    python scripts/step2_generate_social.py "カスタムテーマ"  # テーマ引数指定
"""

import sys
import json
from typing import Optional
from datetime import datetime
from pathlib import Path

# 共通ヘルパーをインポート
sys.path.insert(0, str(Path(__file__).parent))
from generate_content import (
    PERSONA_PROFILE,
    TEST_THEME,
    find_latest_output_dir,
    get_anthropic_client,
    call_claude,
    extract_section,
    send_discord_message,
    send_discord_error,
    load_learnings,
    save_learnings,
)


# ============================================================
# プロンプト定義
# ============================================================

def build_social_prompt(theme: str, note_final_text: str) -> str:
    return f"""
{PERSONA_PROFILE}

---

今回のテーマ: 「{theme}」

以下の確定済みNote記事を読み込み、この内容に **矛盾しない** Xスレッド投稿文と動画台本を生成してください。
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
【VIDEO_SCRIPT_START】
（ここに動画台本を書く）
【VIDEO_SCRIPT_END】
==========

---

### コンテンツ仕様

#### 1. Xスレッド投稿文（3ポスト構成）

**ポスト1: メイン投稿**
- インプレッションを最大化する強いフックと問題提起
- 「えっ、そんなこと可能なの？」と思わせる冒頭文
- 数字・対比・驚きを使って止まらせる
- ハッシュタグ2〜3個を末尾に（#AI活用 #大学生 #Claude 等）
- 「続きはリプ欄へ↓」等でスレッドへの誘導を入れる

**ポスト2: 解説・ノウハウ投稿 (リプライ1)**
- 具体的で役立つノウハウを箇条書きで解説
- コピペしやすいプロンプト例や手順を入れる
- 「これだけで変わった」という説得力ある内容

**ポスト3: 導線投稿 (リプライ2)**
- 「続きやコピペ用プロンプトはNoteで公開中👇」という誘導文
- Note URL のプレースホルダー: [NOTE_URL]
- YouTube URL のプレースホルダー: [YOUTUBE_URL]
- ※リンクはインプレッション低下防止のためこの3ポスト目のみに含める

#### 2. ショート動画台本 (60秒用)

以下の構成で詳細に書いてください:

【フック】(0〜5秒)
テキスト: ...
ナレーション: ...

【本編】(5〜50秒)
テキスト: ...
ナレーション: ...
テロップ指示: ...

【クロージング】(50〜60秒)
テキスト: ...
ナレーション: ...
テロップ指示: ...

以上、すべてを指定の区切り文字を使って出力してください。
"""


def build_learning_analysis_prompt(theme: str, draft_text: str, final_text: str) -> str:
    return f"""
あなたは文章編集の専門家です。
以下の「AI生成初稿」と「人間（蒼）による修正後の確定稿」を比較・分析してください。

テーマ: 「{theme}」

---

【AI生成初稿 (note_draft.md)】
{draft_text}

---

【人間修正後の確定稿 (note_final.md)】
{final_text}

---

上記2つのテキストを比較し、以下の形式のJSONのみを出力してください（説明文は不要）。

{{
  "ng_expressions": [
    "蒼がAIの初稿から削除・変更した表現・フレーズ（文字列のリスト）"
  ],
  "added_humanness": [
    "確定稿で新たに追加された人間味・個性・エピソード・感情表現（文字列のリスト）"
  ],
  "corrections": [
    {{
      "before": "初稿の表現",
      "after": "確定稿での修正後の表現",
      "reason": "修正の意図・理由（推定）"
    }}
  ],
  "summary": "この比較から読み取れる蒼の文章スタイル・修正傾向の総括（200字程度）"
}}

JSONのみ出力してください。余分なテキストは不要です。
"""


# ============================================================
# コンテンツ生成
# ============================================================

def generate_social_content(theme: str, note_final_text: str, client) -> dict:
    """確定稿に基づいて X投稿文と動画台本を生成する"""
    print(f"  [Claude] X投稿文 & 動画台本を生成中...")
    raw_text = call_claude(client, build_social_prompt(theme, note_final_text), max_tokens=4096)

    x_post_1 = extract_section(raw_text, "【X_POST_1_START】", "【X_POST_1_END】")
    x_post_2 = extract_section(raw_text, "【X_POST_2_START】", "【X_POST_2_END】")
    x_post_3 = extract_section(raw_text, "【X_POST_3_START】", "【X_POST_3_END】")
    video_script = extract_section(raw_text, "【VIDEO_SCRIPT_START】", "【VIDEO_SCRIPT_END】")

    # Xスレッド3ポストを1ファイルにまとめる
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
        x_post_combined = ""
        print("  [WARN] Xポストセクションが見つかりませんでした。")

    if not video_script:
        print("  [WARN] VIDEO_SCRIPT セクションが見つかりませんでした。")

    return {
        "x_post": x_post_combined,
        "video_script": video_script,
    }


def analyze_and_learn(theme: str, draft_text: str, final_text: str, client) -> Optional[dict]:
    """draft と final の差分を Claude に分析させ、修正ルールを抽出する"""
    print(f"  [Claude] note_draft.md と note_final.md の差分を分析中...")

    try:
        raw_json_text = call_claude(
            client,
            build_learning_analysis_prompt(theme, draft_text, final_text),
            max_tokens=2048,
            model="claude-haiku-4-5-20251001"
        )

        # JSON 部分だけ抽出（```json ... ``` ブロックにも対応）
        json_text = raw_json_text.strip()
        if "```" in json_text:
            # コードブロック内のJSONを抽出
            import re
            match = re.search(r"```(?:json)?\s*(.*?)\s*```", json_text, re.DOTALL)
            if match:
                json_text = match.group(1)

        analysis = json.loads(json_text)
        print(f"  [学習] 差分分析完了 - NG表現: {len(analysis.get('ng_expressions', []))}件, "
              f"追加人間味: {len(analysis.get('added_humanness', []))}件, "
              f"修正パターン: {len(analysis.get('corrections', []))}件")
        return analysis

    except json.JSONDecodeError as e:
        print(f"  [WARN] 差分分析結果のJSON解析に失敗しました: {e}")
        print(f"  [WARN] 生テキスト（先頭200字）: {raw_json_text[:200]}")
        return None
    except Exception as e:
        print(f"  [WARN] 差分分析中にエラーが発生しました: {e}")
        return None


def update_learnings(theme: str, analysis: dict, output_dir: Path) -> Optional[dict]:
    """learnings.json の writing_rules に分析結果を追記・保存する"""
    learnings = load_learnings()

    # 新しいルールエントリを作成
    now_str = datetime.now().isoformat()
    rule_id = f"rule_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    new_rule = {
        "id": rule_id,
        "extracted_at": now_str,
        "theme": theme,
        "source_dir": output_dir.name,
        "ng_expressions": analysis.get("ng_expressions", []),
        "added_humanness": analysis.get("added_humanness", []),
        "corrections": analysis.get("corrections", []),
        "summary": analysis.get("summary", ""),
    }

    learnings["writing_rules"].append(new_rule)
    save_learnings(learnings)
    print(f"  [学習] learnings.json に新ルール ({rule_id}) を追加しました")
    print(f"  [学習] 蓄積ルール総数: {len(learnings['writing_rules'])} 件")
    return new_rule


# ============================================================
# ファイル保存
# ============================================================

def save_step2_outputs(content: dict, output_dir: Path):
    """X投稿文と動画台本を output_dir に保存する"""
    # x_post.txt
    x_path = output_dir / "x_post.txt"
    x_path.write_text(content["x_post"] or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {x_path}")

    # video_script.txt
    video_path = output_dir / "video_script.txt"
    video_path.write_text(content["video_script"] or "（生成なし）", encoding="utf-8")
    print(f"  [Save] {video_path}")


# ============================================================
# Discord 通知
# ============================================================

def send_step2_completion(content: dict, output_dir: Path, theme: str, new_rule: Optional[dict]):
    """Step 2 完了通知を Discord (#daily-report) へ送信する"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Xポスト1のプレビュー
    x_raw = content["x_post"] or ""
    if "===== ポスト2" in x_raw:
        x_preview = x_raw.split("===== ポスト2")[0].replace("===== ポスト1: メイン投稿 =====\n", "").strip()
    else:
        x_preview = x_raw[:200]
    if not x_preview:
        x_preview = "（生成なし）"

    # 学習サマリー
    if new_rule:
        learning_summary = (
            f"📚 **修正ルール学習完了** (ID: `{new_rule['id']}`)\n"
            f"　NG表現: {len(new_rule.get('ng_expressions', []))}件 / "
            f"追加人間味: {len(new_rule.get('added_humanness', []))}件 / "
            f"修正パターン: {len(new_rule.get('corrections', []))}件\n"
            f"　サマリー: {new_rule.get('summary', '')[:150]}"
        )
    else:
        learning_summary = "⚠️ 修正ルール学習: 差分分析に失敗したためスキップされました"

    message = (
        f"✅ **Step 2: X投稿文＆動画台本の作成完了・修正ルールの学習完了** ({now_str})\n\n"
        f"📌 **テーマ**\n{theme}\n\n"
        f"📁 **保存先** `{output_dir.name}/`\n"
        f"　`x_post.txt` / `video_script.txt`\n\n"
        f"---\n"
        f"🐦 **Xポスト1 (メイン) プレビュー**\n```\n{x_preview[:250]}\n```\n\n"
        f"---\n"
        f"{learning_summary}\n\n"
        f"🎉 **パイプライン完了！** コンテンツの投稿をお忘れなく。"
    )

    send_discord_message("DISCORD_WEBHOOK_DAILY", message)


# ============================================================
# メイン処理
# ============================================================

def main():
    print("=" * 60)
    print("Step 2: X投稿文・動画台本生成 & 修正ルール自動学習")
    print(f"ペルソナ: 蒼(あお) | モデル: claude-sonnet-5 (創作) / claude-haiku-4-5-20251001 (抽出)")
    print("=" * 60)

    # テーマ: コマンドライン引数 or TEST_THEME
    theme = sys.argv[1] if len(sys.argv) > 1 else TEST_THEME
    print(f"\n対象テーマ: {theme}\n")

    try:
        # --- 前提: output_dir の特定 ---
        print("[前提確認] 出力ディレクトリを検索中...")
        output_dir = find_latest_output_dir(theme)

        if output_dir is None:
            print(f"  [ERROR] テーマ '{theme}' に対応する出力フォルダが見つかりません。")
            print("  先に step1_generate_note.py を実行してください。")
            sys.exit(1)

        print(f"  -> 対象フォルダ: {output_dir}")

        # --- note_final.md の存在確認 ---
        final_path = output_dir / "note_final.md"
        if not final_path.exists():
            print(f"\n  [ERROR] note_final.md が見つかりません: {final_path}")
            print("  Note記事を確認・修正して投稿後、確定稿を note_final.md として保存してください。")
            sys.exit(1)

        note_final_text = final_path.read_text(encoding="utf-8")
        print(f"  -> note_final.md 読み込み完了 ({len(note_final_text)} 文字)")

        # --- note_draft.md の読み込み（学習用・任意）---
        draft_path = output_dir / "note_draft.md"
        note_draft_text = None
        if draft_path.exists():
            note_draft_text = draft_path.read_text(encoding="utf-8")
            print(f"  -> note_draft.md 読み込み完了 ({len(note_draft_text)} 文字)")
        else:
            print("  [WARN] note_draft.md が見つかりません。差分学習はスキップされます。")

        # --- Claude クライアントの初期化 ---
        client = get_anthropic_client()

        # Step 2-1: X投稿文 & 動画台本生成
        print("\n[1/4] X投稿文 & 動画台本を生成中...")
        social_content = generate_social_content(theme, note_final_text, client)

        # Step 2-2: ファイル保存
        print("\n[2/4] outputs/ フォルダへ保存中...")
        save_step2_outputs(social_content, output_dir)
        print(f"  -> 保存完了: {output_dir}")

        # Step 2-3: 差分分析 & 学習
        new_rule = None
        if note_draft_text:
            print("\n[3/4] 差分分析 & 修正ルール学習中...")
            analysis = analyze_and_learn(theme, note_draft_text, note_final_text, client)
            if analysis:
                new_rule = update_learnings(theme, analysis, output_dir)
            else:
                print("  [WARN] 差分分析失敗のため learnings.json の更新をスキップします。")
        else:
            print("\n[3/4] note_draft.md が存在しないため差分学習をスキップします。")

        # Step 2-4: Discord 完了通知
        print("\n[4/4] Discord (#daily-report) へ完了通知を送信中...")
        send_step2_completion(social_content, output_dir, theme, new_rule)

        print("\n" + "=" * 60)
        print("✅ Step 2 完了！パイプライン全工程が終了しました。")
        print("=" * 60)
        print(f"\n📁 出力フォルダ: {output_dir}")
        print("   生成ファイル: x_post.txt / video_script.txt")
        if new_rule:
            from generate_content import get_learnings_path
            print(f"   学習ファイル: {get_learnings_path()}")

        # Xポスト1のプレビュー
        print("\n--- Xポスト1 プレビュー ---")
        x_raw = social_content["x_post"] or "（生成なし）"
        if "===== ポスト2" in x_raw:
            print(x_raw.split("===== ポスト2")[0].strip())
            print("... (ポスト2・3は x_post.txt を確認してください)")
        else:
            print(x_raw[:300])
        print("=" * 60)

        sys.exit(0)

    except Exception as e:
        print(f"\n❌ エラーが発生しました: {type(e).__name__}: {e}")
        send_discord_error(e, theme, step="Step 2")
        sys.exit(1)


if __name__ == "__main__":
    main()
