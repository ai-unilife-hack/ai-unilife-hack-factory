"""
日曜日神回モード: 今週の神回動画台本 & 動画アセット生成パイプライン
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    毎週日曜日に実行し、今週（過去7日間）の Note記事の中から
    最も動画映えする「神回テーマ」を1つ選定し、
    高品質な60秒ショート動画台本と動画制作用アセット情報を生成する。

処理フロー:
    [Step 1] 週次データ収集
        → 過去7日間の outputs/ ディレクトリを走査
        → 各記事のメタ情報・note_final.md の内容を収集
        → learnings.json から今週の修正ルールを収集

    [Step 2] 神回テーマ選定
        → 収集データを Claude に渡し「最も動画映えするテーマ」を1つ選定
        → --theme 引数で手動指定も可能

    [Step 3] 高品質動画台本生成（神回仕様）
        → 選定テーマの note_final.md を読み込む
        → learnings.json の writing_rules を参照してペルソナを強化
        → 通常より詳細な5幕構成の台本を生成

    [Step 4] 動画生成アセット出力
        → video_script.txt（神回仕様・高詳細）
        → video_assets.json（BGM・カラーテーマ・効果音タイミング等）
        → Discord (#daily-report) に「今週の神回動画台本の生成完了」を通知

実行方法:
    # 自動選定モード（Claude が最適テーマを選ぶ）
    python scripts/weekly_best_video_pipeline.py

    # 手動テーマ指定モード
    python scripts/weekly_best_video_pipeline.py --theme "テーマ名"

    # 参照日数を変更（デフォルト7日）
    python scripts/weekly_best_video_pipeline.py --days 14

    # 組み合わせ
    python scripts/weekly_best_video_pipeline.py --theme "テーマ" --days 14
"""

import sys
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List

# 共通ヘルパーをインポート
sys.path.insert(0, str(Path(__file__).parent))
from generate_content import (
    PERSONA_PROFILE,
    get_anthropic_client,
    call_claude,
    extract_section,
    send_discord_message,
    send_discord_error,
    scan_weekly_outputs,
    get_this_week_learnings,
)


# ============================================================
# プロンプト定義: 神回テーマ選定
# ============================================================

def build_theme_selection_prompt(weekly_data: List[dict], learning_rules: List[dict]) -> str:
    """今週の記事データから神回テーマを選定させるプロンプト"""

    # 各記事の概要を整形
    articles_summary = ""
    for i, item in enumerate(weekly_data, 1):
        note_preview = ""
        if item["note_final_text"]:
            lines = item["note_final_text"].split("\n")
            note_preview = "\n".join(lines[:5])
        elif item["has_note_draft"]:
            note_preview = "（note_final.md なし、note_draft.md あり）"
        else:
            note_preview = "（コンテンツなし）"

        articles_summary += (
            f"--- 記事{i} ---\n"
            f"日付: {item['date_str']}\n"
            f"テーマ（推定）: {item['theme']}\n"
            f"フォルダ名: {item['dir_name']}\n"
            f"確定稿あり: {'✅' if item['has_note_final'] else '❌'}\n"
            f"記事冒頭:\n{note_preview}\n\n"
        )

    # 今週の修正ルール概要
    rules_summary = ""
    for rule in learning_rules:
        rules_summary += (
            f"- テーマ: {rule.get('theme', '不明')} | "
            f"NG表現{len(rule.get('ng_expressions', []))}件 / "
            f"人間味追加{len(rule.get('added_humanness', []))}件\n"
            f"  サマリー: {rule.get('summary', '')[:100]}\n"
        )
    if not rules_summary:
        rules_summary = "（今週の学習データなし）"

    return f"""
あなたはショート動画コンテンツのプロデューサーです。
以下の今週の Note記事候補リストを分析し、最も「動画映えする神回」になるテーマを1つ選定してください。

【今週の記事候補】
{articles_summary}

【今週蒼の文章から学んだ修正傾向】
{rules_summary}

---

選定基準（優先順）:
1. **確定稿 (note_final.md) が存在する記事** を優先する
2. **Z世代大学生が「バズりやすい」と感じる題材** であること
   - 「時短・効率化」「お金・稼ぎ」「恋愛・人間関係」「将来不安の解消」は強い
   - 数字・対比・驚きが使えるテーマが◎
3. **60秒の動画にまとめやすい** 構造を持つこと（複雑すぎないこと）
4. **蒼のペルソナ（21歳・AI活用大学生）のリアリティが出しやすい** こと

---

以下の形式のJSONのみを出力してください（説明文は不要）:

{{
  "selected_dir_name": "選定されたフォルダ名（例: 20260801_テーマ名）",
  "selected_theme": "選定されたテーマ名",
  "reason": "この記事を神回に選んだ理由（200字以内）",
  "video_hook_idea": "動画の最初5秒でどんなフックを使うか（1〜2文）",
  "key_message": "60秒動画全体で伝えたいたった1つのメッセージ（1文）"
}}

JSONのみ出力してください。
"""


# ============================================================
# プロンプト定義: 神回動画台本生成
# ============================================================

def build_master_video_script_prompt(
    theme: str,
    note_final_text: str,
    learning_rules: List[dict],
    selection_info: dict,
) -> str:
    """神回仕様の高詳細動画台本を生成するプロンプト"""

    # 学習ルールから蒼のスタイル情報を抽出
    ng_expressions = []
    human_touches = []
    for rule in learning_rules:
        ng_expressions.extend(rule.get("ng_expressions", []))
        human_touches.extend(rule.get("added_humanness", []))

    style_notes = ""
    if ng_expressions:
        style_notes += f"【使ってはいけない表現】\n" + "\n".join(f"- {e}" for e in ng_expressions[:10]) + "\n\n"
    if human_touches:
        style_notes += f"【蒼らしい人間味・個性の要素】\n" + "\n".join(f"- {e}" for e in human_touches[:10]) + "\n\n"

    hook_idea = selection_info.get("video_hook_idea", "")
    key_message = selection_info.get("key_message", "")

    return f"""
{PERSONA_PROFILE}

---

今回のテーマ: 「{theme}」

以下の確定済みNote記事を元に、**神回仕様の高品質60秒ショート動画台本**を生成してください。

【確定済みNote記事（note_final.md）】
{note_final_text}

---

【神回の核心情報（AI選定より）】
- 推奨フック案: {hook_idea}
- 核心メッセージ: {key_message}

---

【蒼の文章スタイル（過去記事の学習より）】
{style_notes if style_notes else "（学習データなし - ペルソナ設定に従ってください）"}

---

出力は必ず下記の区切り文字を含む形式を守ってください。

==========
【VIDEO_SCRIPT_START】
（ここに神回仕様動画台本を書く）
【VIDEO_SCRIPT_END】
==========
【VIDEO_ASSETS_START】
（ここに動画制作アセット情報をJSONで書く）
【VIDEO_ASSETS_END】
==========

---

### 神回仕様 動画台本 仕様（60秒・5幕構成）

以下の5幕構成で、各幕を **徹底的に詳細に** 書いてください:

---

**【幕1: フック】(0〜5秒) ← 離脱を防ぐ最重要パート**
- テキスト（画面表示テキスト）:
- ナレーション全文:
- 映像指示（どんな映像/アニメを重ねるか）:
- 感情目標（視聴者にどう感じさせるか）:

**【幕2: 問題提起】(5〜15秒)**
- テキスト:
- ナレーション全文:
- テロップ指示（フォント・色・アニメーション）:
- 映像指示:

**【幕3: 解決策提示】(15〜35秒) ← コアバリュー**
- テキスト:
- ナレーション全文:
- テロップ指示:
- プロンプト表示（もしあれば）:
- 映像指示:

**【幕4: 証拠・体験談】(35〜50秒)**
- テキスト:
- ナレーション全文:
- テロップ指示:
- 映像指示:

**【幕5: CTA・クロージング】(50〜60秒)**
- テキスト:
- ナレーション全文:
- テロップ指示:
- 誘導先（Note/YouTube）:

---

### 動画制作アセット情報（JSONフォーマット）

以下のJSONを【VIDEO_ASSETS_START】〜【VIDEO_ASSETS_END】の中に出力してください:

{{
  "theme": "テーマ名",
  "duration_seconds": 60,
  "target_platform": ["YouTube Shorts", "TikTok", "Instagram Reels"],
  "color_palette": {{
    "primary": "#XXXXXX（メインカラー）",
    "secondary": "#XXXXXX（サブカラー）",
    "accent": "#XXXXXX（アクセントカラー）",
    "background": "#XXXXXX（背景色）",
    "text": "#XXXXXX（テキスト色）",
    "theme_description": "カラーテーマの説明"
  }},
  "typography": {{
    "main_font": "推奨フォント名",
    "style": "Bold/Regular等",
    "animation": "アニメーション種別（例: fade_in, slide_up）"
  }},
  "bgm": {{
    "genre": "BGMジャンル（例: lo-fi hip-hop, upbeat electronic）",
    "tempo": "BPM目安（例: 90-110 BPM）",
    "mood": "雰囲気（例: 集中感・やる気・爽快感）",
    "volume_guide": "ナレーション時: XX%, フック時: XX%"
  }},
  "sound_effects": [
    {{"timing_sec": 0, "sfx": "効果音名・説明"}},
    {{"timing_sec": 5, "sfx": "効果音名・説明"}}
  ],
  "text_overlays": [
    {{
      "timing_sec": 0,
      "duration_sec": 5,
      "text": "表示テキスト",
      "style": "フォント・サイズ・色・アニメーション"
    }}
  ],
  "hashtags": ["#ハッシュタグ1", "#ハッシュタグ2", "#ハッシュタグ3"],
  "thumbnail_concept": "サムネイルのデザインコンセプト（1〜2文）",
  "caption_template": "投稿キャプションのテンプレート（[NOTE_URL]プレースホルダーを含む）"
}}

以上、すべてを指定の区切り文字を使って出力してください。
"""


# ============================================================
# Step 1: 週次データ収集
# ============================================================

def collect_weekly_data(days: int) -> tuple:
    """週次データを収集して返す"""
    print(f"\n  過去 {days} 日間の outputs/ をスキャン中...")
    weekly_data = scan_weekly_outputs(days=days)

    if not weekly_data:
        print(f"  [WARN] 過去 {days} 日間の出力フォルダが見つかりません。")
    else:
        print(f"  -> {len(weekly_data)} 件の記事フォルダを検出")
        for item in weekly_data:
            note_status = "確定稿あり✅" if item["has_note_final"] else "確定稿なし❌"
            print(f"     {item['date_str']} | {item['theme'][:30]} | {note_status}")

    print(f"\n  learnings.json から今週のルールを取得中...")
    learning_rules = get_this_week_learnings(days=days)
    print(f"  -> 今週の学習ルール: {len(learning_rules)} 件")

    return weekly_data, learning_rules


# ============================================================
# Step 2: 神回テーマ選定
# ============================================================

def select_best_theme(
    weekly_data: List[dict],
    learning_rules: List[dict],
    client,
    manual_theme: Optional[str] = None,
) -> tuple:
    """神回テーマを選定する。手動指定がある場合はそちらを優先。"""

    # 確定稿あり記事をフィルタ
    candidates = [d for d in weekly_data if d["has_note_final"]]

    if manual_theme:
        # 手動指定: テーマ名または dir_name でマッチ
        matched = [d for d in weekly_data if manual_theme in d["theme"] or manual_theme in d["dir_name"]]
        if matched:
            selected = matched[0]
            print(f"  [手動] テーマを指定しました: {selected['dir_name']}")
            return selected, {
                "selected_dir_name": selected["dir_name"],
                "selected_theme": selected["theme"],
                "reason": "手動指定",
                "video_hook_idea": "",
                "key_message": "",
            }
        else:
            print(f"  [WARN] 手動指定テーマ '{manual_theme}' に一致する記事が見つかりません。自動選定に切り替えます。")

    if not candidates:
        if weekly_data:
            print("  [WARN] 確定稿 (note_final.md) がある記事がありません。note_draft.md 有りの記事で代替します。")
            candidates = [d for d in weekly_data if d["has_note_draft"]]
        if not candidates:
            raise ValueError(
                f"神回選定に使える記事が見つかりません。"
                f"過去 {len(weekly_data)} 件のフォルダが検出されましたが、"
                "すべて note_final.md も note_draft.md もありません。"
            )

    if len(candidates) == 1:
        selected_dir = candidates[0]
        selection_info = {
            "selected_dir_name": selected_dir["dir_name"],
            "selected_theme": selected_dir["theme"],
            "reason": "今週の唯一の記事候補",
            "video_hook_idea": "",
            "key_message": "",
        }
        print(f"  [自動] 候補が1件のみのため自動選定: {selected_dir['dir_name']}")
        return selected_dir, selection_info

    # Claude に選定させる
    print(f"  [Claude] {len(candidates)} 件の候補から神回テーマを選定中...")
    raw_json = call_claude(
        client,
        build_theme_selection_prompt(candidates, learning_rules),
        max_tokens=1024,
        model="claude-haiku-4-5-20251001"
    )

    # JSON 抽出
    json_text = raw_json.strip()
    if "```" in json_text:
        m = re.search(r"```(?:json)?\s*(.*?)\s*```", json_text, re.DOTALL)
        if m:
            json_text = m.group(1)

    try:
        selection_info = json.loads(json_text)
    except json.JSONDecodeError:
        print(f"  [WARN] 選定結果のJSON解析失敗。最新記事を自動選定します。")
        selected_dir = candidates[0]
        selection_info = {
            "selected_dir_name": selected_dir["dir_name"],
            "selected_theme": selected_dir["theme"],
            "reason": "JSON解析失敗のため最新記事を選定",
            "video_hook_idea": "",
            "key_message": "",
        }
        return selected_dir, selection_info

    # 選定されたフォルダを特定
    selected_dir_name = selection_info.get("selected_dir_name", "")
    selected_dir = next(
        (d for d in weekly_data if d["dir_name"] == selected_dir_name),
        candidates[0]  # マッチしなければ最新を使用
    )

    print(f"  [Claude] 選定: {selected_dir['dir_name']}")
    print(f"  [Claude] 理由: {selection_info.get('reason', '')[:100]}")
    print(f"  [Claude] 動画フック案: {selection_info.get('video_hook_idea', '')}")

    return selected_dir, selection_info


# ============================================================
# Step 3 & 4: 神回台本 & アセット生成
# ============================================================

def generate_master_video(
    selected_dir: dict,
    selection_info: dict,
    learning_rules: List[dict],
    client,
) -> dict:
    """神回仕様の動画台本と動画アセット情報を生成する"""

    theme = selected_dir["theme"]
    note_final_text = selected_dir.get("note_final_text") or ""
    if not note_final_text:
        # note_final.md がない場合は note_draft.md を使用
        draft_path = selected_dir["dir_path"] / "note_draft.md"
        if draft_path.exists():
            note_final_text = draft_path.read_text(encoding="utf-8")
            print(f"  [WARN] note_final.md なし → note_draft.md を使用します")
        else:
            raise ValueError(f"テーマ '{theme}' の記事本文が見つかりません。")

    print(f"  [Claude] 神回動画台本を生成中... (記事: {len(note_final_text)} 文字)")
    raw_text = call_claude(
        client,
        build_master_video_script_prompt(theme, note_final_text, learning_rules, selection_info),
        max_tokens=6000
    )

    video_script = extract_section(raw_text, "【VIDEO_SCRIPT_START】", "【VIDEO_SCRIPT_END】")
    video_assets_raw = extract_section(raw_text, "【VIDEO_ASSETS_START】", "【VIDEO_ASSETS_END】")

    if not video_script:
        print("  [WARN] VIDEO_SCRIPT セクションの抽出失敗。生テキストを使用します。")
        video_script = raw_text

    # アセットJSONをパース
    video_assets = {}
    if video_assets_raw:
        try:
            video_assets = json.loads(video_assets_raw.strip())
        except json.JSONDecodeError:
            print("  [WARN] video_assets の JSON 解析失敗。生テキストを保存します。")
            video_assets = {"raw": video_assets_raw, "parse_error": True}

    return {
        "video_script": video_script,
        "video_assets": video_assets,
    }


def save_weekly_outputs(generated: dict, selected_dir: dict):
    """生成した台本・アセットを output_dir に保存する"""
    output_dir: Path = selected_dir["dir_path"]

    # video_script.txt
    script_path = output_dir / "video_script.txt"
    header = (
        "=" * 60 + "\n"
        "🎬 神回仕様 動画台本（weekly_best_video_pipeline.py 生成）\n"
        f"生成日時: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
        "=" * 60 + "\n\n"
    )
    script_path.write_text(header + (generated["video_script"] or "（生成なし）"), encoding="utf-8")
    print(f"  [Save] {script_path}")

    # video_assets.json
    assets_path = output_dir / "video_assets.json"
    assets_path.write_text(
        json.dumps(generated["video_assets"], ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"  [Save] {assets_path}")

    return output_dir


# ============================================================
# Discord 通知
# ============================================================

def send_weekly_completion(
    generated: dict,
    selected_dir: dict,
    selection_info: dict,
    weekly_data: List[dict],
    days: int,
):
    """日曜日神回モード完了通知を送信"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    output_dir = selected_dir["dir_path"]
    theme = selected_dir["theme"]

    script_preview = "\n".join((generated["video_script"] or "").split("\n")[:8])
    if len(generated["video_script"].split("\n")) > 8:
        script_preview += "\n..."

    assets = generated["video_assets"]
    color_info = ""
    if isinstance(assets, dict) and "color_palette" in assets:
        cp = assets["color_palette"]
        color_info = (
            f"🎨 カラー: `{cp.get('primary','?')}` / `{cp.get('accent','?')}` "
            f"({cp.get('theme_description','')})"
        )
    bgm_info = ""
    if isinstance(assets, dict) and "bgm" in assets:
        bgm = assets["bgm"]
        bgm_info = f"🎵 BGM: {bgm.get('genre','?')} | {bgm.get('mood','?')}"

    message = (
        f"🎬 **【日曜日神回モード】今週の神回動画台本の生成完了** ({now_str})\n\n"
        f"📌 **選定テーマ**\n{theme}\n\n"
        f"📊 **今週の分析** (過去{days}日 / {len(weekly_data)}記事)\n"
        f"　選定理由: {selection_info.get('reason','')[:100]}\n"
        f"　動画フック: {selection_info.get('video_hook_idea','')[:80]}\n\n"
        f"📁 **保存先** `{output_dir.name}/`\n"
        f"　`video_script.txt` ✅ / `video_assets.json` ✅\n\n"
        f"{color_info}\n{bgm_info}\n\n"
        f"---\n"
        f"🎬 **台本プレビュー（冒頭）**\n```\n{script_preview[:400]}\n```\n\n"
        f"🚀 **いよいよ動画制作スタート！**"
    )
    send_discord_message("DISCORD_WEBHOOK_DAILY", message)


# ============================================================
# 引数パース
# ============================================================

def parse_args():
    """引数を解析して (manual_theme, days) を返す"""
    args = sys.argv[1:]
    manual_theme = None
    days = 7

    i = 0
    while i < len(args):
        if args[i] == "--theme" and i + 1 < len(args):
            manual_theme = args[i + 1]
            i += 2
        elif args[i] == "--days" and i + 1 < len(args):
            try:
                days = int(args[i + 1])
            except ValueError:
                pass
            i += 2
        else:
            # 位置引数はテーマ名として扱う
            if not manual_theme and not args[i].startswith("--"):
                manual_theme = args[i]
            i += 1

    return manual_theme, days


# ============================================================
# メイン処理
# ============================================================

def main():
    print("=" * 60)
    print("🌟 日曜日神回モード: 今週の神回動画台本生成")
    print(f"   ペルソナ: 蒼(あお) | モデル: claude-sonnet-5 (創作) / claude-haiku-4-5-20251001 (抽出)")
    print("=" * 60)

    manual_theme, days = parse_args()
    mode_str = f"手動指定: {manual_theme}" if manual_theme else "自動選定"
    print(f"\n  モード: {mode_str} | 参照期間: 過去 {days} 日間\n")

    client = None  # エラー通知用に None で初期化
    selected_dir = {"theme": manual_theme or "（自動選定）"}  # エラー通知用

    try:
        # Step 1: データ収集
        print("[Step 1/4] 週次データを収集中...")
        weekly_data, learning_rules = collect_weekly_data(days)

        if not weekly_data and not manual_theme:
            print(f"\n  [ERROR] 過去 {days} 日間の出力フォルダが見つかりません。")
            print("  平日モードで記事を作成してから再実行してください。")
            sys.exit(1)

        # Step 2: 神回テーマ選定
        print("\n[Step 2/4] 神回テーマを選定中...")
        client = get_anthropic_client()

        # 手動テーマが指定されている場合、weekly_data になくても直接検索
        if manual_theme and not weekly_data:
            from generate_content import find_latest_output_dir
            found_dir = find_latest_output_dir(manual_theme)
            if found_dir:
                note_final_path = found_dir / "note_final.md"
                note_final_text = None
                if note_final_path.exists():
                    note_final_text = note_final_path.read_text(encoding="utf-8")
                weekly_data = [{
                    "dir_name": found_dir.name,
                    "dir_path": found_dir,
                    "date_str": found_dir.name[:8],
                    "theme": manual_theme,
                    "has_note_draft": (found_dir / "note_draft.md").exists(),
                    "has_note_final": note_final_path.exists(),
                    "has_x_post": (found_dir / "x_post.txt").exists(),
                    "has_video_script": (found_dir / "video_script.txt").exists(),
                    "note_final_text": note_final_text,
                }]
            else:
                print(f"  [ERROR] テーマ '{manual_theme}' の出力フォルダが見つかりません。")
                sys.exit(1)

        selected_dir, selection_info = select_best_theme(
            weekly_data, learning_rules, client, manual_theme
        )

        print(f"\n  ✨ 選定テーマ: {selected_dir['theme']}")
        print(f"  📁 フォルダ: {selected_dir['dir_name']}")

        # Step 3 & 4: 神回台本 & アセット生成
        print("\n[Step 3/4] 神回仕様の動画台本 & アセット情報を生成中...")
        generated = generate_master_video(selected_dir, selection_info, learning_rules, client)

        # 保存
        print("\n[Step 3b/4] ファイルを保存中...")
        output_dir = save_weekly_outputs(generated, selected_dir)
        print(f"  -> 保存完了: {output_dir}")

        # Discord 通知
        print("\n[Step 4/4] Discord (#daily-report) へ完了通知を送信中...")
        send_weekly_completion(generated, selected_dir, selection_info, weekly_data, days)

        print("\n" + "=" * 60)
        print("✅ 日曜日神回モード 完了！")
        print("=" * 60)
        print(f"\n📁 出力フォルダ: {output_dir}")
        print("   生成ファイル:")
        print("     video_script.txt    ... 神回仕様・5幕構成動画台本")
        print("     video_assets.json   ... BGM・カラー・テロップ等のメタ情報")
        print("\n🎬 動画制作を始めましょう！")
        print("=" * 60)

        sys.exit(0)

    except SystemExit:
        raise
    except Exception as e:
        print(f"\n❌ エラー: {type(e).__name__}: {e}")
        theme_for_error = selected_dir.get("theme", "（不明）") if selected_dir else "（不明）"
        send_discord_error(e, theme_for_error, step="日曜日神回モード")
        sys.exit(1)


if __name__ == "__main__":
    main()
