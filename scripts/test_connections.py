"""
環境動作確認スクリプト (Environment Connectivity Test)
==========================================
Z世代人生攻略法｜蒼(あお) - AI自動化コンテンツ事業

目的:
    本番の自動化パイプラインを組む前に、以下の疎通確認だけを行う。
      1. Claude API (Anthropic) に簡単な質問を投げ、応答が返るか
      2. Discord Webhook (#daily-report / #error) にテスト通知を送れるか

    記事生成・画像生成・note連携・自動投稿などは一切行わない。
    「土台となる接続がすべて機能しているか」だけを確認するためのスクリプト。

設計方針:
    - APIキー/Webhook URLはすべて環境変数から読み込む(ハードコード禁止)
    - ローカル実行時は python-dotenv 経由で .env を読み込む
      (GitHub Actions上ではSecretsが自動的に環境変数として渡されるため、
       .envが無くてもそのまま動作する)
    - このスクリプトは読み取り確認のみ。自動公開・自動投稿は行わない
      (Human-in-the-Loopが必要になるのは、この後作るドラフト生成スクリプトから)

実行方法:
    1. .env.example を .env にコピーし、実際のキーを記入(.envはgit管理外)
    2. pip install -r requirements.txt
    3. python scripts/test_connections.py

    内容を確認した上で、ご自身の環境で実行してください。
    (本テストはDiscordの実チャンネルに実際に1件ずつ通知が届きます)
"""

import os
import sys
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()  # ローカル実行時に .env を読み込む(GitHub Actions上では何もしない)
except ImportError:
    pass  # dotenv未インストールでも、環境変数が直接設定されていれば動作する


def test_claude_api() -> bool:
    """Claude APIに簡単な質問を投げ、応答が返るかを確認する"""
    print("\n[1/3] Claude API 疎通確認...")

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("  NG: 環境変数 ANTHROPIC_API_KEY が見つかりません")
        return False

    try:
        from anthropic import Anthropic
    except ImportError:
        print("  NG: anthropicライブラリが未インストールです (pip install anthropic)")
        return False

    try:
        client = Anthropic(api_key=api_key)
        # 疎通確認だけなので、コストの低いHaiku 4.5を使用
        # (記事執筆本番ではSonnet 5を使う想定 -> 別スクリプトで切り替え)
        model = "claude-haiku-4-5-20251001"
        message = client.messages.create(
            model=model,
            max_tokens=100,
            messages=[
                {"role": "user", "content": "「接続テスト成功」と一言だけ返してください。"}
            ],
        )
        reply_text = "".join(
            block.text for block in message.content if block.type == "text"
        )
        print(f"  OK: 応答受信 (model={model}) -> {reply_text.strip()}")
        return True
    except Exception as e:
        print(f"  NG: Claude APIエラー -> {e}")
        return False


def test_discord_webhook(env_var_name: str, label: str) -> bool:
    """指定したDiscord Webhookにテスト通知を1件送信する"""
    print(f"\n[{label}] Discord Webhook 疎通確認...")

    webhook_url = os.environ.get(env_var_name)
    if not webhook_url:
        print(f"  NG: 環境変数 {env_var_name} が見つかりません")
        return False

    try:
        import requests
    except ImportError:
        print("  NG: requestsライブラリが未インストールです (pip install requests)")
        return False

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "content": f"[接続テスト] {label} チャンネルへの通知テストです。({now})"
    }

    try:
        response = requests.post(webhook_url, json=payload, timeout=10)
        if response.status_code in (200, 204):
            print(f"  OK: 送信成功 (status={response.status_code})")
            return True
        else:
            print(f"  NG: 送信失敗 (status={response.status_code}) -> {response.text}")
            return False
    except Exception as e:
        print(f"  NG: Discord Webhookエラー -> {e}")
        return False


def test_exa_api() -> bool:
    """Exa APIで簡単な検索を1件実行し、結果が返るかを確認する
    (無料枠内のごく軽い呼び出しのため、確認プロンプトなしで実行する)
    """
    print("\n[Exa] Exa API 疎通確認...")

    api_key = os.environ.get("EXA_API_KEY")
    if not api_key:
        print("  NG: 環境変数 EXA_API_KEY が見つかりません")
        return False

    try:
        from exa_py import Exa
    except ImportError:
        print("  NG: exa_pyライブラリが未インストールです (pip install exa_py)")
        return False

    try:
        exa = Exa(api_key=api_key)
        result = exa.search("接続テスト", num_results=1)
        count = len(result.results)
        print(f"  OK: 検索成功 (取得件数={count})")
        return True
    except Exception as e:
        print(f"  NG: Exa APIエラー -> {e}")
        return False


def _confirm_paid_call(label: str, note: str) -> bool:
    """課金が発生する呼び出しの前に、ターミナル上で実行確認を取る"""
    print(f"\n[{label}] {note}")
    answer = input(f"  {label} のテストを実行しますか？実際に課金が発生します。 (y/N): ").strip().lower()
    return answer == "y"


def test_fal_api():
    """fal.ai (FLUX.1)で画像を1枚生成し、疎通確認する
    実際に画像生成が走るため課金が発生する。事前に確認を取る。
    """
    if not _confirm_paid_call(
        "FAL", "fal-ai/flux/schnell で画像を1枚生成します(数円程度の課金)。"
    ):
        print("  SKIP: ユーザーの判断によりスキップしました")
        return None

    api_key = os.environ.get("FAL_KEY")
    if not api_key:
        print("  NG: 環境変数 FAL_KEY が見つかりません")
        return False

    try:
        import fal_client
    except ImportError:
        print("  NG: fal-clientライブラリが未インストールです (pip install fal-client)")
        return False

    try:
        # fal_clientはFAL_KEY環境変数を自動的に読み込む
        result = fal_client.run(
            "fal-ai/flux/schnell",
            arguments={"prompt": "a simple test image, minimal, connectivity check"},
        )
        image_url = result["images"][0]["url"]
        print(f"  OK: 画像生成成功 -> {image_url}")
        return True
    except Exception as e:
        print(f"  NG: FAL APIエラー -> {e}")
        return False


def test_ideogram_api():
    """Ideogramで文字入り画像を1枚生成し、疎通確認する
    実際に画像生成が走るため課金が発生する。事前に確認を取る。
    """
    if not _confirm_paid_call(
        "Ideogram", "Ideogram 4.0 で文字入り画像を1枚生成します(プランに応じて課金)。"
    ):
        print("  SKIP: ユーザーの判断によりスキップしました")
        return None

    api_key = os.environ.get("IDEOGRAM_API_KEY")
    if not api_key:
        print("  NG: 環境変数 IDEOGRAM_API_KEY が見つかりません")
        return False

    try:
        import requests
    except ImportError:
        print("  NG: requestsライブラリが未インストールです (pip install requests)")
        return False

    try:
        response = requests.post(
            "https://api.ideogram.ai/v1/ideogram-v4/generate",
            headers={"Api-Key": api_key},
            json={"text_prompt": "接続テスト, test image, minimal"},
            timeout=60,
        )
        if response.status_code == 200:
            image_url = response.json()["data"][0]["url"]
            print(f"  OK: 画像生成成功 -> {image_url}")
            return True
        else:
            print(f"  NG: 送信失敗 (status={response.status_code}) -> {response.text}")
            return False
    except Exception as e:
        print(f"  NG: Ideogram APIエラー -> {e}")
        return False


def main():
    print("=" * 50)
    print("環境動作確認スクリプト を開始します")
    print("=" * 50)

    results = {
        "Claude API": test_claude_api(),
        "Discord (#daily-report)": test_discord_webhook(
            "DISCORD_WEBHOOK_DAILY", "daily-report"
        ),
        "Discord (#error)": test_discord_webhook(
            "DISCORD_WEBHOOK_ERROR", "error"
        ),
        "Exa API": test_exa_api(),
        "FAL (FLUX.1)": test_fal_api(),
        "Ideogram": test_ideogram_api(),
    }

    print("\n" + "=" * 50)
    print("結果サマリー")
    print("=" * 50)
    failed = False
    for name, ok in results.items():
        if ok is None:
            status = "SKIP"
        elif ok:
            status = "OK"
        else:
            status = "NG"
            failed = True
        print(f"  [{status}] {name}")

    if failed:
        print("\n一部の疎通確認に失敗しました。上記のエラー内容を確認してください。")
        sys.exit(1)
    else:
        print("\n実行した疎通確認はすべて成功しました。")
        sys.exit(0)


if __name__ == "__main__":
    main()
