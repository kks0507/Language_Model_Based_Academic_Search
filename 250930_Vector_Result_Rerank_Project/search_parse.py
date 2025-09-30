import requests
import json
import re
from typing import List, Dict, Any, Optional

TAG_RE = re.compile(r"<[^>]+>")

def _clean_text(text: Any) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    text = TAG_RE.sub("", text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()

def _extract_from_results(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    results = payload.get("results", payload)
    book_results = results.get("book_results", [])
    if not isinstance(book_results, list):
        book_results = [book_results]
    out: List[Dict[str, Any]] = []
    for item in book_results:
        if not isinstance(item, dict):
            continue
        out.append({
            "work_id": item.get("work_id"),
            "work_title": _clean_text(item.get("work_title", "")),
            "work_author": _clean_text(item.get("work_author", "")),
            "work_synopsis": _clean_text(item.get("work_synopsis", "")),
        })
    return out

def fetch_and_parse_results(user_query: str) -> List[Dict[str, Any]]:
    """
    API를 호출하고, 응답에서 work_id/work_title/work_author/work_synopsis 4개만 추출.
    디버그 로그: 응답 헤더 + 본문 앞 500자 출력
    """
    url = "http://115.145.129.143:40002/v1.0_beta/v1.0_beta/prompt"
    params = {"prompt": user_query, "homepageid": 1}
    headers = {
        "Accept": "text/event-stream, application/json;q=0.9, */*;q=0.8"
    }

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=60, stream=True)
        resp.raise_for_status()

        # === 디버그 로그 출력 ===
        print("=== [DEBUG] 응답 헤더 ===")
        for k, v in resp.headers.items():
            print(f"{k}: {v}")
        print("=== [DEBUG] 응답 본문 앞 500자 ===")
        sample = resp.content.decode("utf-8", errors="replace")
        print(sample[:2500])
        print("========================")

        ctype = (resp.headers.get("Content-Type") or "").lower()

        # 1) JSON 응답
        if "application/json" in ctype:
            data = resp.json()
            return _extract_from_results(data)

        # 2) SSE / 텍스트 스트리밍
        parsed: List[Dict[str, Any]] = []
        last_payload: Optional[Dict[str, Any]] = None

        data_buffer_lines: list[str] = []

        def _flush_buffer():
            nonlocal parsed, last_payload, data_buffer_lines
            if not data_buffer_lines:
                return
            jtxt = "\n".join(data_buffer_lines).strip()
            data_buffer_lines = []
            try:
                payload = json.loads(jtxt)
                last_payload = payload
                if (
                    isinstance(payload, dict)
                    and isinstance(payload.get("results"), dict)
                    and "book_results" in payload["results"]
                ):
                    parsed = _extract_from_results(payload)
            except json.JSONDecodeError:
                pass

        for raw in resp.iter_lines(decode_unicode=True):
            if raw is None:
                continue
            line = raw.rstrip("\n")

            if not line:  # 빈 줄 → 이벤트 경계
                _flush_buffer()
                continue

            if line.startswith("data:"):
                data_buffer_lines.append(line[5:].lstrip())
                continue

        _flush_buffer()

        if parsed:
            return parsed
        if isinstance(last_payload, dict):
            return _extract_from_results(last_payload)

        return []

    except requests.exceptions.Timeout:
        print("API 요청 시간이 초과되었습니다.")
        return []
    except requests.exceptions.RequestException as e:
        print(f"API 요청 오류: {e}")
        return []
    except json.JSONDecodeError as e:
        print("API 응답이 JSON 형식이 아닙니다:", str(e))
        return []

# --- 테스트 실행용 ---
if __name__ == "__main__":
    query = input("검색어를 입력하세요: ").strip()
    results = fetch_and_parse_results(query)
    print("=== 최종 파싱 결과 ===")
    print(json.dumps(results, ensure_ascii=False, indent=2))
