import json
from urllib.parse import quote
from gmssl import sm2
import requests

# 固定服务端地址与登录端点
BASE_URL = "http://gym.lejurobot.com"
TOKEN_ENDPOINT = "/api/kuavo-auth/token"
CAPTCHA_ENDPOINT = "/api/kuavo-auth/captcha"
SM2_PUBLIC_KEY = (
    "04e30e94891d8269967e41f2b2e099b644cb510639958fa1662213fb00d97e68"
    "dad1a7bef815a1edeaa0db4a7d0abc6e0a3ad0c93c2aac3aad8e7adc6f16f86bd6"
)
# 客户端认证信息（从浏览器请求中获取）
CLIENT_AUTH = "Basic a3Vhdm9fZGF0YWh1YjprdWF2b19kYXRhaHViX3NlY3JldA=="

def sm2_encrypt_hex(public_key_hex: str, plain: str) -> str:
    """使用SM2公钥加密明文，返回hex字符串"""
    sm2_crypt = sm2.CryptSM2(public_key=public_key_hex, private_key=None)
    enc_bytes = sm2_crypt.encrypt(plain.encode("utf-8"))
    return enc_bytes.hex()

def get_captcha():
    """获取验证码"""
    try:
        response = requests.get(
            f"{BASE_URL}{CAPTCHA_ENDPOINT}",
            headers={
                "Authorization": CLIENT_AUTH,
                "Accept": "application/json",
            }
        )
        if response.status_code == 200:
            data = response.json()
            return data.get("key"), data.get("image")
        else:
            print(f"✗ 获取验证码失败，状态码: {response.status_code}")
            return None, None
    except Exception as e:
        print(f"✗ 获取验证码异常: {str(e)}")
        return None, None

def request_token(account: str, password: str, captcha_code: str = None, captcha_key: str = None):
    """通过 HTTP 请求登录接口获取 access_token"""
    if not account or not password:
        print("✗ 账号或密码为空，请检查输入")
        return None

    # 加密密码
    enc_pwd_hex = sm2_encrypt_hex(SM2_PUBLIC_KEY, password)

    # 构建表单数据
    data = {
        "grantType": "password",
        "refreshToken": "",
        "tenantId": "000000",
        "account": account,
        "password": enc_pwd_hex,
    }

    # 如果提供了验证码，添加到请求中
    if captcha_code and captcha_key:
        data["code"] = captcha_code
        data["key"] = captcha_key

    url = f"{BASE_URL}{TOKEN_ENDPOINT}"

    # 请求头
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
        "Authorization": CLIENT_AUTH,
        "Connection": "keep-alive",
        "Host": BASE_URL.split("//")[-1],
    }

    try:
        # 发起 POST 请求
        print(f"🔍 请求 URL: {url}")
        print(f"🔍 请求数据: {data}")
        response = requests.post(url, headers=headers, data=data)
        print(f"🔍 响应状态码: {response.status_code}")
        print(f"🔍 响应内容: {response.text}")

        if response.status_code != 200:
            print(f"✗ 登录请求失败，状态码: {response.status_code}")
            try:
                error_data = response.json()
                print(f"✗ 错误详情: {error_data}")
            except:
                pass
            return None

        # 解析响应
        resp = response.json()

        # 尝试多种可能的路径获取 access_token
        access_token = None
        if resp.get("data"):
            access_token = resp["data"].get("accessToken") or resp["data"].get("access_token")
        if not access_token:
            access_token = resp.get("accessToken") or resp.get("access_token")

        if not access_token:
            print("✗ 登录失败，未返回 access_token")
            print(f"✗ 响应数据: {resp}")
            return None

        print("✓ 登录成功")
        return access_token
    except Exception as e:
        print(f"✗ 登录流程异常: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

if __name__ == "__main__":
    account = input("请输入账号: ")
    password = input("请输入密码: ")

    # 先尝试不使用验证码登录
    print("\n尝试登录（不使用验证码）...")
    token = request_token(account, password)

    # 如果失败，尝试使用验证码
    if not token:
        print("\n需要验证码，正在获取...")
        captcha_key, captcha_image = get_captcha()
        if captcha_key and captcha_image:
            print(f"验证码图片（Base64）: {captcha_image[:50]}...")
            print("请在浏览器中打开以下链接查看验证码:")
            print(f"data:image/png;base64,{captcha_image}")
            captcha_code = input("请输入验证码: ")
            token = request_token(account, password, captcha_code, captcha_key)

    if token:
        print(f"\n✅ 获取到的 access_token: {token}")
    else:
        print("\n❌ 未能获取 access_token")