"""
HTML/CSS + Playwright によるプロ品質 Note サムネイル自動生成モジュール
================================================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

デザイン仕様:
    - 16:9 比率 (1200 x 675 px), device_scale_factor=2 (Retina品質)
    - 超大型極太タイトル (68px〜88px / Noto Sans JP 900)
    - 情報密度の高いプレゼンスライド表紙レイアウト
    - 上部「【完全保存版】カテゴリバッジ」
    - 黄帯・白背景の「サブタイトル強調ボックス」
    - 右側「ビフォーアフター実績・3ステップフローカード」
    - ディープネイビー & リッチゴールド & 鮮烈シアンのグラデーション
"""

import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ============================================================
# 右側ビフォーアフター / ステップカード定義
# ============================================================

CARD_AI = """
<div class="stat-card">
  <div class="stat-header">⚡ PROMPT EFFECT</div>
  <div class="stat-main">
    <div class="stat-before">3h</div>
    <div class="stat-arrow">➔</div>
    <div class="stat-after">30<span class="unit">min</span></div>
  </div>
  <div class="stat-badge">作業時間 83% 削減</div>
  <div class="step-flow">
    <div class="step-item"><span class="step-num">1</span>構成</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">2</span>生成</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">3</span>完成</div>
  </div>
</div>
"""

CARD_STUDY = """
<div class="stat-card">
  <div class="stat-header">🎓 GRADE UP</div>
  <div class="stat-main">
    <div class="stat-before">C</div>
    <div class="stat-arrow">➔</div>
    <div class="stat-after">S<span class="unit">評価</span></div>
  </div>
  <div class="stat-badge">レポート最高評価達成</div>
  <div class="step-flow">
    <div class="step-item"><span class="step-num">1</span>調査</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">2</span>論理</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">3</span>推敲</div>
  </div>
</div>
"""

CARD_TIME = """
<div class="stat-card">
  <div class="stat-header">⏱️ TIME SAVING</div>
  <div class="stat-main">
    <div class="stat-before">6h</div>
    <div class="stat-arrow">➔</div>
    <div class="stat-after">1<span class="unit">時間</span></div>
  </div>
  <div class="stat-badge">効率 6倍 UP</div>
  <div class="step-flow">
    <div class="step-item"><span class="step-num">1</span>自動化</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">2</span>要約</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">3</span>出力</div>
  </div>
</div>
"""

CARD_DEFAULT = """
<div class="stat-card">
  <div class="stat-header">🔥 LIFE HACK</div>
  <div class="stat-main">
    <div class="stat-after" style="font-size:42px;">100%<span class="unit">再現</span></div>
  </div>
  <div class="stat-badge">即実践テンプレート同梱</div>
  <div class="step-flow">
    <div class="step-item"><span class="step-num">1</span>コピペ</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">2</span>入力</div>
    <div class="step-sep">›</div>
    <div class="step-item"><span class="step-num">3</span>解決</div>
  </div>
</div>
"""

CARDS = {
    "ai":      CARD_AI,
    "study":   CARD_STUDY,
    "time":    CARD_TIME,
    "default": CARD_DEFAULT,
}


# ============================================================
# テーマ設定
# ============================================================

THEMES = {
    "ai_tech": {
        "keywords": ["ai", "claude", "chatgpt", "gpt", "gemini", "人工知能", "プロンプト",
                     "機械学習", "llm", "生成", "自動化", "chatbot", "ローカルllm"],
        "bg":           "linear-gradient(135deg, #050d1a 0%, #0c1836 45%, #140938 100%)",
        "accent":       "#00e5ff",
        "accent2":      "#7c3aed",
        "accent_gold":  "#ffd700",
        "bar_gradient": "linear-gradient(90deg, #00e5ff, #7c3aed, #ffd700)",
        "badge_prefix": "【完全保存版】",
        "category":     "🤖 AI活用プロンプト術",
        "subtitle":     "コピペで即使える！実検証済みの3段階プロンプト全文",
        "card_key":     "ai",
    },
    "study": {
        "keywords": ["レポート", "勉強", "大学", "学習", "テスト", "授業", "就活", "es",
                     "課題", "試験", "卒論", "研究", "ゼミ", "ガクチカ", "自己pr"],
        "bg":           "linear-gradient(135deg, #080d1e 0%, #0e1e3e 45%, #180d2e 100%)",
        "accent":       "#ffd700",
        "accent2":      "#ef4444",
        "accent_gold":  "#00e5ff",
        "bar_gradient": "linear-gradient(90deg, #ffd700, #ff6b35, #ef4444)",
        "badge_prefix": "【即実践ノウハウ】",
        "category":     "📚 大学生活・就活攻略",
        "subtitle":     "評価S・選考通過率が跳ね上がる実践テンプレ",
        "card_key":     "study",
    },
    "time": {
        "keywords": ["時間", "短縮", "節約", "効率", "半分", "速く", "早く", "分で",
                     "時間を", "min", "hour", "削減", "スピード"],
        "bg":           "linear-gradient(135deg, #0d0500 0%, #220e00 45%, #1a0800 100%)",
        "accent":       "#ff6b35",
        "accent2":      "#ffd700",
        "accent_gold":  "#00e5ff",
        "bar_gradient": "linear-gradient(90deg, #ff6b35, #ffd700, #00e5ff)",
        "badge_prefix": "【爆速効率化】",
        "category":     "⚡ 時短・効率化テク",
        "subtitle":     "作業時間を劇的に削減して自分の時間を取り戻す",
        "card_key":     "time",
    },
    "default": {
        "keywords": [],
        "bg":           "linear-gradient(135deg, #0a0614 0%, #160e36 45%, #0e0624 100%)",
        "accent":       "#ec4899",
        "accent2":      "#8b5cf6",
        "accent_gold":  "#ffd700",
        "bar_gradient": "linear-gradient(90deg, #ec4899, #8b5cf6, #00e5ff)",
        "badge_prefix": "【徹底解説】",
        "category":     "✨ Z世代人生攻略法",
        "subtitle":     "蒼が実際に使って効果を検証したリアル体験談",
        "card_key":     "default",
    },
}


# ============================================================
# HTML テンプレート
# ============================================================

HTML_TEMPLATE = """\
<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=1200">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@700;900&family=Montserrat:wght@800;900&display=swap" rel="stylesheet">
<style>
*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }
html, body {
  width: 1200px;
  height: 675px;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}
.container {
  width: 1200px;
  height: 675px;
  background: __BG__;
  position: relative;
  display: flex;
  align-items: stretch;
  overflow: hidden;
  font-family: 'Noto Sans JP', 'Helvetica Neue', sans-serif;
}

/* ── 背景光彩 ── */
.bg-glow-top {
  position: absolute;
  width: 650px; height: 650px;
  border-radius: 50%;
  background: radial-gradient(circle, __ACCENT__25 0%, transparent 65%);
  top: -220px; left: -100px;
  pointer-events: none;
}
.bg-glow-right {
  position: absolute;
  width: 500px; height: 500px;
  border-radius: 50%;
  background: radial-gradient(circle, __ACCENT2__20 0%, transparent 65%);
  bottom: -150px; right: -50px;
  pointer-events: none;
}
.bg-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(__ACCENT__0c 1px, transparent 1px),
    linear-gradient(90deg, __ACCENT__0c 1px, transparent 1px);
  background-size: 50px 50px;
  opacity: 0.5;
  pointer-events: none;
}

/* ── メインレイアウト (左右 2カラム) ── */
.main-wrapper {
  position: relative;
  z-index: 2;
  display: flex;
  width: 100%;
  height: 100%;
  padding: 44px 50px 48px 56px;
}

/* ── 左パネル (730px 幅・テキスト主導) ── */
.left-content {
  flex: 0 0 730px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
}

/* ── 上部カテゴリバッジ ── */
.badge-group {
  display: flex;
  align-items: center;
  gap: 12px;
}
.badge-prefix {
  background: __ACCENT_GOLD__;
  color: #050b14;
  font-weight: 900;
  font-size: 15px;
  padding: 5px 14px;
  border-radius: 6px;
  letter-spacing: 0.05em;
  box-shadow: 0 2px 12px rgba(255,215,0,0.3);
}
.badge-category {
  background: rgba(255,255,255,0.08);
  border: 1.5px solid __ACCENT__;
  color: __ACCENT__;
  font-weight: 700;
  font-size: 15px;
  padding: 4px 18px;
  border-radius: 100px;
  letter-spacing: 0.06em;
}

/* ── 超大型 タイトル ── */
.title-container {
  margin-top: 14px;
  margin-bottom: 16px;
}
.title {
  font-family: 'Noto Sans JP', sans-serif;
  font-weight: 900;
  font-size: __TITLE_SIZE__px;
  line-height: 1.22;
  color: #ffffff;
  letter-spacing: -0.03em;
  word-break: break-all;
  overflow-wrap: break-word;
  text-shadow: 0 4px 20px rgba(0,0,0,0.6);
}
.title span.highlight {
  color: __ACCENT_GOLD__;
  background: linear-gradient(180deg, transparent 65%, __ACCENT__40 65%);
}

/* ── サブタイトル帯 (黄帯・高コントラスト) ── */
.subtitle-box {
  display: flex;
  align-items: center;
  gap: 12px;
  background: linear-gradient(90deg, rgba(255,215,0,0.18) 0%, rgba(255,107,53,0.10) 100%);
  border-left: 5px solid __ACCENT_GOLD__;
  border-radius: 0 8px 8px 0;
  padding: 10px 18px;
  margin-bottom: 20px;
}
.subtitle-text {
  font-size: 17px;
  font-weight: 700;
  color: #ffffff;
  line-height: 1.4;
  letter-spacing: 0.02em;
}

/* ── フッター著者名 ── */
.footer-author {
  display: flex;
  align-items: center;
  gap: 12px;
}
.author-avatar {
  width: 32px; height: 32px;
  border-radius: 50%;
  background: __BAR_GRADIENT__;
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: 'Montserrat', sans-serif;
  font-weight: 900;
  font-size: 14px;
  color: #050b14;
  box-shadow: 0 0 10px __ACCENT__88;
}
.author-info {
  display: flex;
  flex-direction: column;
}
.author-name {
  font-size: 15px;
  font-weight: 900;
  color: #ffffff;
  letter-spacing: 0.05em;
}
.author-sub {
  font-size: 11px;
  font-weight: 700;
  color: __ACCENT__;
  letter-spacing: 0.12em;
}

/* ── 右パネル (360px 幅・実績ビジュアルカード) ── */
.right-content {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

/* ── 実績・カードスタイル ── */
.stat-card {
  width: 340px;
  background: rgba(10, 20, 40, 0.75);
  backdrop-filter: blur(12px);
  border: 1.5px solid __ACCENT__55;
  border-radius: 20px;
  padding: 26px 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  box-shadow: 0 12px 40px rgba(0,0,0,0.5), inset 0 1px 1px rgba(255,255,255,0.15);
  position: relative;
  overflow: hidden;
}
.stat-card::before {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 3px;
  background: __BAR_GRADIENT__;
}

.stat-header {
  font-family: 'Montserrat', sans-serif;
  font-weight: 900;
  font-size: 12px;
  letter-spacing: 0.22em;
  color: __ACCENT__;
  margin-bottom: 12px;
}

.stat-main {
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 12px;
  margin-bottom: 12px;
}

.stat-before {
  font-family: 'Montserrat', sans-serif;
  font-weight: 900;
  font-size: 38px;
  color: rgba(255,255,255,0.4);
  text-decoration: line-through;
}

.stat-arrow {
  font-size: 26px;
  color: __ACCENT_GOLD__;
  font-weight: 900;
}

.stat-after {
  font-family: 'Montserrat', 'Noto Sans JP', sans-serif;
  font-weight: 900;
  font-size: 56px;
  color: #ffffff;
  text-shadow: 0 0 20px __ACCENT__aa;
}
.stat-after .unit {
  font-size: 20px;
  margin-left: 2px;
  color: __ACCENT_GOLD__;
}

.stat-badge {
  background: linear-gradient(90deg, __ACCENT__33, __ACCENT2__33);
  border: 1px solid __ACCENT__88;
  color: #ffffff;
  font-size: 13px;
  font-weight: 900;
  padding: 5px 16px;
  border-radius: 100px;
  margin-bottom: 20px;
  letter-spacing: 0.05em;
}

.step-flow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  background: rgba(255,255,255,0.04);
  border-radius: 10px;
  padding: 10px 14px;
}
.step-item {
  font-size: 12px;
  font-weight: 900;
  color: rgba(255,255,255,0.9);
  display: flex;
  align-items: center;
  gap: 4px;
}
.step-num {
  background: __ACCENT_GOLD__;
  color: #000;
  width: 18px; height: 18px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 900;
}
.step-sep {
  color: __ACCENT__;
  font-weight: 900;
  font-size: 16px;
}

/* ── 下部強調バー ── */
.bottom-bar {
  position: absolute;
  bottom: 0; left: 0; right: 0;
  height: 6px;
  background: __BAR_GRADIENT__;
}
</style>
</head>
<body>
<div class="container">
  <!-- 背景波紋 & グリッド -->
  <div class="bg-grid"></div>
  <div class="bg-glow-top"></div>
  <div class="bg-glow-right"></div>

  <!-- メインコンテンツ -->
  <div class="main-wrapper">
    <!-- 左パネル -->
    <div class="left-content">
      <div>
        <div class="badge-group">
          <span class="badge-prefix">__BADGE_PREFIX__</span>
          <span class="badge-category">__CATEGORY__</span>
        </div>
        <div class="title-container">
          <h1 class="title">__TITLE__</h1>
        </div>
        <div class="subtitle-box">
          <span class="subtitle-text">__SUBTITLE__</span>
        </div>
      </div>

      <div class="footer-author">
        <div class="author-avatar">AO</div>
        <div class="author-info">
          <span class="author-name">蒼（あお）</span>
          <span class="author-sub">Z世代人生攻略法 ｜ 現役大学生AIラボ</span>
        </div>
      </div>
    </div>

    <!-- 右パネル (カード) -->
    <div class="right-content">
      __CARD__
    </div>
  </div>

  <!-- 下部バー -->
  <div class="bottom-bar"></div>
</div>
</body>
</html>
"""


# ============================================================
# ロジック関数
# ============================================================

def detect_theme(theme_text: str) -> str:
    """テーマキーワードからデザインテーマを自動検出する"""
    text_lower = theme_text.lower()
    for key, cfg in THEMES.items():
        if key == "default":
            continue
        if any(kw in text_lower for kw in cfg["keywords"]):
            return key
    return "default"


def _title_font_size(title: str) -> int:
    """タイトル文字数に応じて超大型フォントサイズ（68px〜88px）を自動調整する"""
    n = len(title)
    if n <= 12:  return 88
    if n <= 18:  return 78
    if n <= 24:  return 70
    if n <= 32:  return 62
    if n <= 40:  return 54
    return 46


def build_html(title: str) -> tuple[str, str]:
    """
    HTML テンプレートにテーマ情報を流し込んで完成させる。

    Returns:
        (html_string, theme_key)
    """
    theme_key = detect_theme(title)
    cfg = THEMES[theme_key]
    card = CARDS[cfg["card_key"]]

    html = HTML_TEMPLATE
    replacements = {
        "__BG__":           cfg["bg"],
        "__ACCENT__":       cfg["accent"],
        "__ACCENT2__":      cfg["accent2"],
        "__ACCENT_GOLD__":  cfg["accent_gold"],
        "__BAR_GRADIENT__": cfg["bar_gradient"],
        "__BADGE_PREFIX__": cfg["badge_prefix"],
        "__CATEGORY__":     cfg["category"],
        "__TITLE__":        title,
        "__SUBTITLE__":     cfg["subtitle"],
        "__TITLE_SIZE__":   str(_title_font_size(title)),
        "__CARD__":         card,
    }
    for k, v in replacements.items():
        html = html.replace(k, v)

    return html, theme_key


def capture_screenshot(html_content: str, output_path: Path) -> bool:
    """
    Playwright (Headless Chrome) で HTML をレンダリングして
    1200x675px の PNG スクリーンショットを保存する。
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  [Screenshot] playwright がインストールされていません。")
        print("  [Screenshot] `.venv\\Scripts\\playwright.exe install chromium` を実行してください。")
        return False

    temp_file = None
    try:
        # 一時 HTML ファイルを書き出す
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".html", delete=False,
            encoding="utf-8", prefix="thumb_"
        ) as f:
            f.write(html_content)
            temp_file = Path(f.name)

        file_url = temp_file.as_uri()
        print(f"  [Screenshot] 一時ファイル: {temp_file.name}")

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 1200, "height": 675},
                device_scale_factor=2,   # Retina 品質
            )
            page = context.new_page()

            # ページ読み込み
            page.goto(file_url, wait_until="domcontentloaded", timeout=15_000)
            # Google Fonts が読み込まれるのを待つ
            page.wait_for_timeout(2800)

            # スクリーンショット撮影
            output_path.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(
                path=str(output_path),
                clip={"x": 0, "y": 0, "width": 1200, "height": 675},
                full_page=False,
                type="png",
            )

            context.close()
            browser.close()

        file_size = output_path.stat().st_size
        print(f"  [Screenshot] ✅ 保存完了: {output_path}")
        print(f"  [Screenshot] ファイルサイズ: {file_size:,} bytes")
        return True

    except Exception as e:
        print(f"  [Screenshot] ❌ エラー: {type(e).__name__}: {e}")
        return False

    finally:
        if temp_file and temp_file.exists():
            try:
                temp_file.unlink()
            except Exception:
                pass


def _update_metadata(output_dir: Path, theme: str, theme_key: str, prompt_title: str):
    """output_dir/metadata.json にサムネイル生成情報を追記する"""
    meta_path = output_dir / "metadata.json"
    existing = {}
    if meta_path.exists():
        try:
            existing = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    existing["thumbnail"] = {
        "generated_at": datetime.now().isoformat(),
        "method": "HTML/CSS + Playwright (Headless Chrome)",
        "theme_key": theme_key,
        "size": "1200x675 (16:9)",
        "font": "Noto Sans JP 900 + Montserrat",
        "title_used": prompt_title,
        "file": "thumbnail.png",
    }
    if "theme" not in existing:
        existing["theme"] = theme

    meta_path.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"  [Meta] metadata.json 更新: {meta_path.name}")


# ============================================================
# 公開メイン関数
# ============================================================

def generate_thumbnail(theme: str, output_dir: Path) -> Path | None:
    """
    HTML/CSS テンプレート + Playwright でサムネイルを生成して保存する。

    Args:
        theme      : 記事テーマ（タイトルとして HTML に挿入）
        output_dir : 保存先ディレクトリ

    Returns:
        保存した thumbnail.png の Path。失敗時は None。
    """
    print(f"  [Thumbnail] テーマ: {theme}")
    print(f"  [Thumbnail] 方式: HTML/CSS (超大型タイポグラフィ + 情報密度最適化) + Playwright")

    # テーマ自動検出
    theme_key = detect_theme(theme)
    cfg = THEMES[theme_key]
    print(f"  [Thumbnail] デザインテーマ: {theme_key} / カテゴリ: {cfg['category']}")

    # HTML 生成
    html_content, theme_key = build_html(theme)

    # スクリーンショット
    thumb_path = output_dir / "thumbnail.png"
    success = capture_screenshot(html_content, thumb_path)

    if not success:
        return None

    # metadata.json 更新
    _update_metadata(output_dir, theme, theme_key, theme)
    return thumb_path


# ============================================================
# 単体実行用エントリーポイント
# ============================================================

def main():
    """単体テスト: python scripts/generate_thumbnail.py [テーマ名]"""
    theme = sys.argv[1] if len(sys.argv) > 1 else "Claudeを使ってレポート作成時間を3時間→30分に短縮するAI活用術"

    project_root = Path(__file__).parent.parent
    outputs_root = project_root / "outputs"

    if outputs_root.exists():
        dirs = sorted(
            [d for d in outputs_root.iterdir() if d.is_dir()],
            key=lambda d: d.stat().st_mtime,
            reverse=True,
        )
        output_dir = dirs[0] if dirs else outputs_root / "test_thumbnail"
    else:
        output_dir = outputs_root / "test_thumbnail"

    print("=" * 60)
    print("🖼️  スライドサムネイル生成テスト (HTML/CSS + Playwright)")
    print("=" * 60)
    print(f"  テーマ : {theme}")
    print(f"  保存先 : {output_dir}")
    print(f"  サイズ : 1200 x 675 px (16:9)")
    print()

    start = datetime.now()
    result = generate_thumbnail(theme, output_dir)
    elapsed = (datetime.now() - start).total_seconds()

    if result:
        print(f"\n{'=' * 60}")
        print(f"✅ 完了！ ({elapsed:.1f}秒)")
        print(f"   {result}")
        print(f"{'=' * 60}")
        print("\n💡 別テーマで試す場合:")
        print('   python scripts/generate_thumbnail.py "大学生の就活をAIで効率化する方法"')
    else:
        print(f"\n{'=' * 60}")
        print("❌ サムネイル生成に失敗しました。")
        print("   Playwright が未インストールの場合:")
        print("   .venv\\Scripts\\playwright.exe install chromium")
        print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
