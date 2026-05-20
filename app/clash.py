import base64
import json
from collections import defaultdict
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import yaml

from .text import clean_obj, clean_text, has_control_chars


SS_CIPHERS = {
    "aes-128-gcm",
    "aes-192-gcm",
    "aes-256-gcm",
    "chacha20-ietf-poly1305",
    "xchacha20-ietf-poly1305",
    "aes-128-cfb",
    "aes-192-cfb",
    "aes-256-cfb",
    "aes-128-ctr",
    "aes-192-ctr",
    "aes-256-ctr",
    "chacha20-ietf",
    "chacha20",
    "salsa20",
    "rc4-md5",
}


def build_clash_config(nodes: list[dict[str, Any]]) -> str:
    proxies = build_proxy_items(nodes)
    names = [item["name"] for item in proxies]
    groups = _build_proxy_groups(proxies)

    config = {
        "port": 7890,
        "socks-port": 7891,
        "allow-lan": True,
        "mode": "rule",
        "log-level": "info",
        "proxy-groups": groups,
        "proxies": proxies,
        "rules": ["MATCH,PROXY"],
    }
    return yaml.safe_dump(clean_obj(config), allow_unicode=True, sort_keys=False)


def build_proxy_list(nodes: list[dict[str, Any]]) -> str:
    return yaml.safe_dump(
        {"proxies": build_proxy_items(nodes)},
        allow_unicode=True,
        sort_keys=False,
    )


def build_proxy_items(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    proxies = []
    used_names = set()
    for node in nodes:
        item = _proxy_from_node(node)
        if not item:
            continue
        item = clean_obj(item)
        if not _valid_proxy(item):
            continue
        if _yaml_contains_escaped_control(item):
            continue
        item["name"] = _unique_name(item["name"], used_names)
        proxies.append(item)
    return proxies


def _build_proxy_groups(proxies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    names = [item["name"] for item in proxies]
    if not names:
        return [
            {"name": "PROXY", "type": "select", "proxies": ["DIRECT"]},
            {"name": "AUTO", "type": "select", "proxies": ["DIRECT"]},
        ]

    country_groups = _group_names_by_country(names)
    country_group_names = list(country_groups.keys())
    select_options = ["AUTO", "FALLBACK", *country_group_names, "DIRECT"]

    groups = [
        {
            "name": "PROXY",
            "type": "select",
            "proxies": select_options,
        },
        {
            "name": "AUTO",
            "type": "url-test",
            "proxies": names,
            "url": "http://www.gstatic.com/generate_204",
            "interval": 300,
            "tolerance": 50,
        },
        {
            "name": "FALLBACK",
            "type": "fallback",
            "proxies": names,
            "url": "http://www.gstatic.com/generate_204",
            "interval": 300,
        },
    ]

    for group_name, group_nodes in country_groups.items():
        groups.append(
            {
                "name": group_name,
                "type": "url-test",
                "proxies": group_nodes,
                "url": "http://www.gstatic.com/generate_204",
                "interval": 300,
                "tolerance": 50,
            }
        )

    return groups


def _group_names_by_country(names: list[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for name in names:
        code = name.split("|", 1)[0].strip().upper() or "UN"
        grouped[code].append(name)

    preferred = ["HK", "TW", "JP", "SG", "US", "KR", "DE", "NL", "GB", "CA", "FR", "UN"]
    ordered_codes = [code for code in preferred if code in grouped]
    ordered_codes.extend(sorted(code for code in grouped if code not in preferred))
    return {_country_group_name(code): grouped[code] for code in ordered_codes}


def _country_group_name(code: str) -> str:
    labels = {
        "HK": "HK | Hong Kong",
        "TW": "TW | Taiwan",
        "JP": "JP | Japan",
        "SG": "SG | Singapore",
        "US": "US | United States",
        "KR": "KR | Korea",
        "DE": "DE | Germany",
        "NL": "NL | Netherlands",
        "GB": "GB | United Kingdom",
        "CA": "CA | Canada",
        "FR": "FR | France",
        "UN": "UN | Other",
    }
    return labels.get(code, f"{code} | Region")


def _proxy_from_node(node: dict[str, Any]) -> dict[str, Any] | None:
    raw = clean_text(node.get("raw", ""))
    if raw.lstrip().startswith("proxies:"):
        try:
            data = yaml.safe_load(raw)
            proxy = data["proxies"][0]
            proxy["name"] = _display_name(node)
            return proxy
        except Exception:
            return None

    if raw.startswith("vmess://"):
        return _vmess_to_clash(node, raw)
    if raw.startswith("trojan://"):
        return _trojan_to_clash(node, raw)
    if raw.startswith("ss://"):
        return _ss_to_clash(node, raw)
    if raw.startswith("ssr://"):
        return _ssr_to_clash(node, raw)
    return None


def _vmess_to_clash(node: dict[str, Any], raw: str) -> dict[str, Any] | None:
    payload = _b64(raw.removeprefix("vmess://"))
    if not payload:
        return None
    data = json.loads(payload)
    proxy = {
        "name": _display_name(node),
        "type": "vmess",
        "server": data.get("add"),
        "port": int(data.get("port")),
        "uuid": data.get("id"),
        "alterId": int(data.get("aid", 0) or 0),
        "cipher": data.get("scy") or "auto",
        "udp": True,
    }
    network = data.get("net")
    if network:
        proxy["network"] = network
    if data.get("tls") == "tls":
        proxy["tls"] = True
        if data.get("sni"):
            proxy["servername"] = data.get("sni")
    if network == "ws":
        proxy["ws-opts"] = {
            "path": data.get("path") or "/",
            "headers": {"Host": data.get("host") or data.get("add")},
        }
    return proxy


def _trojan_to_clash(node: dict[str, Any], raw: str) -> dict[str, Any] | None:
    parsed = urlparse(raw)
    if not parsed.hostname or not parsed.port or not parsed.username:
        return None
    params = parse_qs(parsed.query)
    proxy = {
        "name": _display_name(node),
        "type": "trojan",
        "server": parsed.hostname,
        "port": parsed.port,
        "password": unquote(parsed.username),
        "udp": True,
        "skip-cert-verify": params.get("allowInsecure", ["0"])[0] in {"1", "true"},
    }
    sni = params.get("sni") or params.get("peer")
    if sni:
        proxy["sni"] = sni[0]
    return proxy


def _ss_to_clash(node: dict[str, Any], raw: str) -> dict[str, Any] | None:
    body = raw.removeprefix("ss://").split("#", 1)[0]
    if "@" not in body:
        decoded = _b64(body)
        if not decoded:
            return None
        body = decoded
    parsed = urlparse("ss://" + body)
    if not parsed.hostname or not parsed.port:
        return None
    userinfo = unquote(parsed.username or "")
    if ":" not in userinfo:
        decoded_userinfo = _b64(userinfo)
        userinfo = decoded_userinfo or userinfo
    if ":" not in userinfo:
        return None
    cipher, password = userinfo.split(":", 1)
    return {
        "name": _display_name(node),
        "type": "ss",
        "server": parsed.hostname,
        "port": parsed.port,
        "cipher": cipher,
        "password": password,
        "udp": True,
    }


def _ssr_to_clash(node: dict[str, Any], raw: str) -> dict[str, Any] | None:
    payload = _b64(raw.removeprefix("ssr://"))
    if not payload:
        return None
    base, _, query = payload.partition("/?")
    parts = base.split(":")
    if len(parts) < 6:
        return None
    params = parse_qs(query)
    return {
        "name": _display_name(node),
        "type": "ssr",
        "server": parts[0],
        "port": int(parts[1]),
        "cipher": parts[3],
        "password": _b64(parts[5]) or parts[5],
        "protocol": parts[2],
        "obfs": parts[4],
        "protocol-param": _b64(params.get("protoparam", [""])[0]) or "",
        "obfs-param": _b64(params.get("obfsparam", [""])[0]) or "",
        "udp": True,
    }


def _b64(value: str) -> str | None:
    value = "".join(value.strip().split()).replace("-", "+").replace("_", "/")
    value += "=" * (-len(value) % 4)
    try:
        return base64.b64decode(value, validate=True).decode("utf-8")
    except Exception:
        return None


def _display_name(node: dict[str, Any]) -> str:
    latency = node.get("latency_ms")
    suffix = f" {latency}ms" if latency else ""
    return clean_text(f"{node.get('country') or 'UN'} | {node.get('name') or node['server']}{suffix}", "proxy")


def _unique_name(name: str, used_names: set[str]) -> str:
    base = clean_text(name, "proxy")
    candidate = base
    index = 2
    while candidate in used_names:
        candidate = f"{base} #{index}"
        index += 1
    used_names.add(candidate)
    return candidate


def _valid_proxy(proxy: dict[str, Any]) -> bool:
    required = ["name", "type", "server", "port"]
    if not all(proxy.get(key) not in {None, ""} for key in required):
        return False
    if has_control_chars(proxy):
        return False
    if proxy.get("type") == "ss" and proxy.get("cipher") not in SS_CIPHERS:
        return False
    return True


def _yaml_contains_escaped_control(proxy: dict[str, Any]) -> bool:
    dumped = yaml.safe_dump(proxy, allow_unicode=True, sort_keys=False)
    return "\\x" in dumped or "\\0" in dumped
