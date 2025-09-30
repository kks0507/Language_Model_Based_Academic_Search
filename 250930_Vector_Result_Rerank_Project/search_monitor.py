from typing import List, Optional, Any, Dict
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, validator

# 외부 모듈: 사용자가 제공한 함수
# search_parse.fetch_and_parse_results(query: str) -> List[Dict[str, Any]]
#   반환 예: [{"work_id": 123, "work_title": "...", "work_author": "...", "work_synopsis": "..."}]
# search_rerank.rerank_with_gemini(query: str, items: List[Dict]]) -> Dict[str, Any]
#   반환 예: {"reason": "...", "work_id": [123, 456, ...]}
from search_parse import fetch_and_parse_results
from search_rerank import rerank_with_gemini

# ---------------------------
# Pydantic Schemas
# ---------------------------
class Item(BaseModel):
    work_id: int = Field(..., description="작품 ID")
    work_title: str = Field(..., description="제목")
    work_author: str = Field(..., description="저자")
    work_synopsis: str = Field(..., description="시놉시스 요약")

class ParseRequest(BaseModel):
    query: str = Field(..., min_length=1, description="검색 질의")

class ParseResponse(BaseModel):
    items: List[Item]

class RerankRequest(BaseModel):
    query: str = Field(..., min_length=1)
    items: List[Item]

    @validator("items")
    def items_not_empty(cls, v):
        if not v:
            raise ValueError("items는 비어 있을 수 없습니다.")
        return v

class RerankResponse(BaseModel):
    # 사용자가 구현한 rerank 결과(JSON)를 그대로 담기 위해 Any 허용
    # 기본 가이드는 {"reason": str, "work_id": List[int]} 형태
    result: Dict[str, Any]

class CombinedRequest(BaseModel):
    query: str = Field(..., min_length=1)

class CombinedResponse(BaseModel):
    parsed_items: List[Item]
    rerank_result: Dict[str, Any]

# ---------------------------
# FastAPI App
# ---------------------------
app = FastAPI(title="Search & Rerank API", version="1.0.0")

# 필요 시 도메인 교체
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],           # 배포 시 필요한 도메인으로 제한 권장
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------
# Health Check
# ---------------------------
@app.get("/health")
def health():
    return {"status": "ok"}

# ---------------------------
# 1) Parse Only
# ---------------------------
@app.post("/search/parse", response_model=ParseResponse)
def parse_only(req: ParseRequest):
    try:
        raw_items = fetch_and_parse_results(req.query)
        # 최소한의 스키마 밸리데이션/정규화
        items: List[Item] = []
        for r in raw_items:
            items.append(
                Item(
                    work_id=int(r.get("work_id")),
                    work_title=str(r.get("work_title", "")),
                    work_author=str(r.get("work_author", "")),
                    work_synopsis=str(r.get("work_synopsis", "")),
                )
            )
        return ParseResponse(items=items)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"parse 실패: {e}")

# ---------------------------
# 2) Rerank Only
# ---------------------------
@app.post("/search/rerank", response_model=RerankResponse)
def rerank_only(req: RerankRequest):
    try:
        # Pydantic Item → dict 변환 (사용자 구현 함수가 dict 기대)
        items_dicts = [i.dict() for i in req.items]
        result = rerank_with_gemini(req.query, items_dicts)
        if not isinstance(result, dict):
            raise ValueError("rerank 결과는 dict여야 합니다.")
        return RerankResponse(result=result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"rerank 실패: {e}")

# ---------------------------
# 3) Parse + Rerank (Combined)
# ---------------------------
@app.post("/search", response_model=CombinedResponse)
def parse_and_rerank(req: CombinedRequest):
    try:
        # 1단계: 파싱
        raw_items = fetch_and_parse_results(req.query)
        items: List[Item] = []
        for r in raw_items:
            items.append(
                Item(
                    work_id=int(r.get("work_id")),
                    work_title=str(r.get("work_title", "")),
                    work_author=str(r.get("work_author", "")),
                    work_synopsis=str(r.get("work_synopsis", "")),
                )
            )

        # 2단계: 리랭크
        result = rerank_with_gemini(req.query, [i.dict() for i in items])
        if not isinstance(result, dict):
            raise ValueError("rerank 결과는 dict여야 합니다.")

        return CombinedResponse(parsed_items=items, rerank_result=result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"combined 실패: {e}")
