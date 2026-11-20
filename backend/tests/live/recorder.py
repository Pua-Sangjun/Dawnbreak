"""LLM 관찰 기록 저장소. conftest 와 테스트가 같은 모듈 객체를 보도록 따로 둔다 (conftest 는 별도 모듈 이름으로 로드된다)."""

OBSERVATIONS = []


def observe(**record):
    OBSERVATIONS.append(record)
