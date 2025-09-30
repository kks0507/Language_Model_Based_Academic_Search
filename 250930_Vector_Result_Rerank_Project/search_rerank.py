import os
import json
import re
import google.generativeai as genai

# ====== 1) Gemini 초기화 ======
# 스크립트 실행 전 터미널에서 환경변수를 직접 설정해야 합니다.
# 예: export GEMINI_API_KEY="YOUR_API_KEY"
if not os.environ.get("GEMINI_API_KEY"):
    raise RuntimeError("GEMINI_API_KEY 환경변수가 설정되어야 합니다.")
genai.configure(api_key=os.environ["GEMINI_API_KEY"])

def _truncate(s: str, n: int = 600) -> str:
    s = "" if s is None else str(s)
    return (s[: n - 1] + "…") if len(s) > n else s

def _extract_json(text: str):
    """본문/코드블록 어디에 있든 JSON 객체만 뽑아 파싱"""
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if m:
        return json.loads(m.group(1))
    m = re.search(r"(\{(?:[^{}]|(?1))*\})", text, re.S)
    if m:
        return json.loads(m.group(1))
    raise ValueError("JSON 파싱 실패")

def rerank_with_gemini(query: str, book_list: list):
    """
    4개 키만 사용: work_id, work_title, work_author, work_synopsis
    반환: {"reason": "...", "work_id": [ ... ]}
    """
    try:
        # 사용자가 지정한 모델 이름으로 변경
        model = genai.GenerativeModel('gemini-2.5-flash-lite-preview-06-17')
    except Exception as e:
        return {"error": f"모델 초기화 오류: {e}"}

    if not book_list:
        return {"reason": "입력 목록이 비었습니다.", "work_id": []}

    # 책 목록 요약(필수 4키만)
    lines = []
    for idx, b in enumerate(book_list, start=1):
        wid = b.get("work_id")
        if wid is None:
            continue
        title = b.get("work_title", "")
        author = b.get("work_author", "")
        synopsis = _truncate(b.get("work_synopsis", ""))
        lines.append(f"[{idx}] work_id: {wid}, 제목: {title}, 저자: {author}, 시놉시스: {synopsis}")
    context = "\n".join(lines)

    if not context:
        return {"reason": "유효한 work_id가 없습니다.", "work_id": []}

    prompt = f"""
    당신은 도서 큐레이션 전문가입니다.

    [사용자 질문]
    "{query}"

    [책 목록]
    {context}

    [요청]
    1. 사용자 질문과 가장 관련성 높은 책들을 순서대로 반환하세요. (사용자의 질문과 관련성이 떨어진다고 판단하면 제외.)
    2. 선택된 책들의 work_id만 JSON 배열로 반환하세요.
    3. JSON은 두 개의 키만 가져야 합니다:
        - "reason": 선택한 책을 추천한 이유를 사용자의 질문과 연계하여 설명 
        - "work_id": 관련성 순서대로 정렬된 work_id 리스트
    4. JSON만 출력하세요. 다른 텍스트는 포함하지 마세요.
        {{
            "reason": " ",
            "work_id": ['work_id' 리스트]
        }}
    """

    try:
        resp = model.generate_content(prompt)
        return _extract_json(resp.text or "")
    except Exception as e:
        return {"error": f"Gemini API 오류: {e}"}