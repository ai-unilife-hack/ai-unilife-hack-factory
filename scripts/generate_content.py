"""
共通ヘルパーモジュール & エントリーポイント (generate_content.py)
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    2段階パイプラインの共通定数・ユーティリティ関数を集約する。
    単体実行時は Step 1 → 人間確認 → Step 2 の流れを案内する。

2段階パイプラインの流れ:
    [Step 1] python scripts/step1_generate_note.py
        → note_draft.md / thumbnail_prompt.txt を生成
        → Discord (#daily-report) に「Step 1完了」を通知

    ▼ 人間作業 ▼
        Note記事を確認・修正して投稿
        修正後の確定稿を outputs/YYYYMMDD_テーマ/note_final.md に保存

    [Step 2] python scripts/step2_generate_social.py
        → x_post.txt / video_script.txt を生成
        → note_draft.md と note_final.md の差分を分析 → learnings.json に保存
        → Discord (#daily-report) に「Step 2完了」を通知

ペルソナ「蒼(あお)」プロフィール:
    - 21歳・大学生 / 中性的な外見と雰囲気
    - 一人称: 私
    - 口調: 丁寧語・敬語ベースだが堅すぎない親しみやすいトーン
    - 特徴: AIをフル活用して大学生活をアップデートしている等身大の存在
    - コンテンツ方針: 説得力ある実体験 + 具体的な再現プロンプト
"""

import os
import re
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # GitHub Actions 等、直接環境変数が設定される場合は不要

# ============================================================
# ペルソナ定義
# ============================================================
PERSONA_PROFILE = """
あなたは「蒼(あお)」というペルソナです。以下の設定に完全に従ってください。

【プロフィール】
- 名前: 蒼(あお) / 21歳 / 国内某大学3年生
- 外見・雰囲気: 中性的でスタイリッシュ。目が鋭くクールに見えるが、話すと親しみやすい
- 一人称: 「私」
- 口調: 丁寧語・敬語ベース。でも堅すぎず、Z世代らしい柔らかさがある
- キャラクター: AI活用を軸に大学生活を最適化中。勉強・バイト・就活・趣味すべてにAIを使いこなす

【コンテンツ方針】
- 「私自身が実際に使ってみた」という等身大のリアリティを持たせる
- 読者が「自分でもできる」と思えるよう、具体的なプロンプト例を必ず含める
- 抽象論ではなく「こうやったら〇〇になった」という劇的変化の実体験を軸にする
- 説得力があり、読み進めると自然にやってみたくなるような流れを作る
- Z世代大学生が共感できる言葉遣い・事例を選ぶ
"""

# ============================================================
# テストテーマ（Step 1 / Step 2 共通）
# ============================================================
TEST_THEME = "Claudeを使ってレポート作成時間を3時間から30分に短縮するAI活用術"

# ============================================================
# 共通ユーティリティ
# ============================================================

def slugify_theme(theme: str) -> str:
    """テーマ名をフォルダ名に使える形式に変換する"""
    slug = theme[:20]
    slug = re.sub(r'[\\/:*?"<>|\s]', '_', slug)
    return slug


def get_output_dir(theme: str, date_str: str = None) -> Path:
    """outputs/YYYYMMDD_テーマ/ パスを返す（作成はしない）"""
    if date_str is None:
        date_str = datetime.now().strftime("%Y%m%d")
    theme_slug = slugify_theme(theme)
    folder_name = f"{date_str}_{theme_slug}"
    project_root = Path(__file__).parent.parent
    return project_root / "outputs" / folder_name


def find_latest_output_dir(theme: str) -> Optional[Path]:
    """テーマに一致する最新の output ディレクトリを返す（存在しない場合は None）"""
    project_root = Path(__file__).parent.parent
    outputs_root = project_root / "outputs"
    if not outputs_root.exists():
        return None
    theme_slug = slugify_theme(theme)

    # 日付_テーマ形式でマッチするディレクトリを検索
    # os.path.getmtime（最終更新日時）が新しい順にソートする
    matched = sorted(
        [d for d in outputs_root.iterdir() if d.is_dir() and theme_slug in d.name],
        key=lambda d: os.path.getmtime(d),
        reverse=True  # 最新順
    )
    return matched[0] if matched else None


def get_anthropic_client():
    """Anthropic クライアントを返す"""
    from anthropic import Anthropic
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("環境変数 ANTHROPIC_API_KEY が設定されていません")
    return Anthropic(api_key=api_key)


def call_claude(client, prompt: str, max_tokens: int = 4096, model: str = "claude-sonnet-5") -> str:
    """Claude API を呼び出してテキストを返す"""
    message = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        messages=[{"role": "user", "content": prompt}]
    )
    raw_text = "".join(
        block.text for block in message.content if block.type == "text"
    )
    print(f"  [Claude] 入力トークン: {message.usage.input_tokens}, "
          f"出力トークン: {message.usage.output_tokens}")
    return raw_text


def extract_section(text: str, start_tag: str, end_tag: str) -> str:
    """区切りタグで囲まれたセクションを抽出する"""
    pattern = rf"{re.escape(start_tag)}\n?(.*?)\n?{re.escape(end_tag)}"
    match = re.search(pattern, text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""

# ============================================================
# Discord 通知
# ============================================================

def send_discord_message(webhook_env_key: str, message: str):
    """Discord Webhook にメッセージを送信する汎用関数"""
    import requests

    webhook_url = os.environ.get(webhook_env_key)
    if not webhook_url:
        print(f"  [WARN] {webhook_env_key} が未設定のためスキップします")
        return

    # Discord の文字数制限: 2000文字
    if len(message) > 2000:
        message = message[:1990] + "\n..."

    try:
        response = requests.post(webhook_url, json={"content": message}, timeout=10)
        if response.status_code in (200, 204):
            print(f"  [Discord] 送信 OK (status={response.status_code})")
        else:
            print(f"  [Discord] 送信 NG (status={response.status_code}) -> {response.text}")
    except Exception as e:
        print(f"  [Discord] 送信失敗 -> {e}")


def send_discord_error(error: Exception, theme: str, step: str = ""):
    """エラー通知を #error チャンネルへ送信する"""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    step_label = f" [{step}]" if step else ""
    message = (
        f"❌ **コンテンツ生成エラー{step_label}** ({now_str})\n\n"
        f"📌 **テーマ**\n{theme}\n\n"
        f"🔴 **エラー内容**\n```\n{type(error).__name__}: {error}\n```"
    )
    send_discord_message("DISCORD_WEBHOOK_ERROR", message)


# ============================================================
# learnings.json 管理
# ============================================================

def get_learnings_path() -> Path:
    """プロジェクトルートの learnings.json パスを返す"""
    project_root = Path(__file__).parent.parent
    return project_root / "learnings.json"


def load_learnings() -> dict:
    """learnings.json を読み込む（存在しない場合は初期値を返す）"""
    path = get_learnings_path()
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"writing_rules": []}


def save_learnings(data: dict):
    """learnings.json を保存する"""
    path = get_learnings_path()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [Save] {path}")


# ============================================================
# 週次データスキャン
# ============================================================

def scan_weekly_outputs(days: int = 7) -> List[dict]:
    """
    過去 days 日間の outputs/ ディレクトリを走査し、
    各フォルダのメタ情報リストを返す。

    Returns:
        [
            {
                "dir_name": "20260801_テーマ",
                "dir_path": Path(...),
                "date_str": "20260801",
                "theme": "テーマ名（フォルダ名から推定）",
                "has_note_draft": bool,
                "has_note_final": bool,
                "has_x_post": bool,
                "has_video_script": bool,
                "note_final_text": str | None,  # note_final.md の内容
            },
            ...
        ]
    """
    project_root = Path(__file__).parent.parent
    outputs_root = project_root / "outputs"
    if not outputs_root.exists():
        return []

    cutoff = datetime.now() - timedelta(days=days)
    result = []

    for d in sorted(outputs_root.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        # フォルダ名の先頭8文字が YYYYMMDD 形式かチェック
        dir_name = d.name
        if len(dir_name) < 8:
            continue
        date_part = dir_name[:8]
        try:
            folder_date = datetime.strptime(date_part, "%Y%m%d")
        except ValueError:
            continue

        if folder_date < cutoff:
            continue  # 対象期間外

        # テーマ名: YYYYMMDD_ の後ろ部分（_ をスペースに戻す）
        theme_slug = dir_name[9:] if len(dir_name) > 9 else dir_name
        theme_display = theme_slug.replace("_", " ")

        note_final_path = d / "note_final.md"
        note_final_text = None
        if note_final_path.exists():
            try:
                note_final_text = note_final_path.read_text(encoding="utf-8")
            except Exception:
                pass

        result.append({
            "dir_name": dir_name,
            "dir_path": d,
            "date_str": date_part,
            "theme": theme_display,
            "has_note_draft": (d / "note_draft.md").exists(),
            "has_note_final": note_final_path.exists(),
            "has_x_post": (d / "x_post.txt").exists(),
            "has_video_script": (d / "video_script.txt").exists(),
            "has_thumbnail": (d / "thumbnail.png").exists(),
            "note_final_text": note_final_text,
        })

    return result


def get_this_week_learnings(days: int = 7) -> List[dict]:
    """
    learnings.json から過去 days 日以内に追加された writing_rules のみ返す。
    """
    learnings = load_learnings()
    cutoff = datetime.now() - timedelta(days=days)
    result = []
    for rule in learnings.get("writing_rules", []):
        try:
            extracted_at = datetime.fromisoformat(rule.get("extracted_at", ""))
            if extracted_at >= cutoff:
                result.append(rule)
        except ValueError:
            pass  # 日付パース失敗はスキップ
    return result


# ============================================================
# エントリーポイント（案内表示）
# ============================================================

def main():
    print("=" * 60)
    print("AI コンテンツ パイプライン 一覧")
    print("ペルソナ: 蒼(あお) | モデル: claude-sonnet-5 (創作) / claude-haiku-4-5-20251001 (抽出)")
    print("=" * 60)
    print("""
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
📅 【平日モード】Note & X 軽量パイプライン（推奨）
   scripts/daily_text_pipeline.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Phase A: Note初稿生成（video_scriptなし・軽量）
  ─────────────────────────────────────────────
  python scripts/daily_text_pipeline.py
  python scripts/daily_text_pipeline.py "テーマ名"

    → 出力: note_draft.md / thumbnail_prompt.txt
    → Discord (#daily-report) に Phase A 完了通知

  ▼ 人間作業 ▼  note_draft.md を修正 → Note投稿 → note_final.md 保存

  Phase B: X投稿文生成 + 差分学習（video_scriptなし）
  ─────────────────────────────────────────────
  python scripts/daily_text_pipeline.py --phase-b
  python scripts/daily_text_pipeline.py --phase-b "テーマ名"
  python scripts/daily_text_pipeline.py --auto      ← 自動判定

    → 出力: x_post.txt
    → 学習: learnings.json 更新
    → Discord (#daily-report) に Phase B 完了通知

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🌟 【日曜日神回モード】今週の神回動画台本生成
   scripts/weekly_best_video_pipeline.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  python scripts/weekly_best_video_pipeline.py           ← 自動選定
  python scripts/weekly_best_video_pipeline.py --theme "テーマ名"  ← 手動指定
  python scripts/weekly_best_video_pipeline.py --days 14  ← 参照日数変更

    → 過去7日間の outputs/ から神回テーマを Claude が選定
    → 出力: video_script.txt（5幕構成・高詳細）
             video_assets.json（BGM/カラー/効果音タイミング等）
    → Discord (#daily-report) に神回完了通知

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔧 【旧2段階パイプライン】（互換性維持）
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

  Step 1: python scripts/step1_generate_note.py
  Step 2: python scripts/step2_generate_social.py

    → Step 2 は X投稿文 + 動画台本を同時生成（平日には重い）

""")
    print("=" * 60)
    print("▶ 平日モードから始める:")
    print("  python scripts/daily_text_pipeline.py")
    print("")
    print("▶ 日曜日に神回動画を生成する:")
    print("  python scripts/weekly_best_video_pipeline.py")
    print("=" * 60)


if __name__ == "__main__":
    main()
