"""흐르는 AI 답(`POST /api/v3/ai/stream`)을 단계로 나눈 것.

request(검사·승인·실행 잡기) → sse(머리말·사건 보내기) → prompt(재료와 프롬프트) → call(부르기) → post(다듬기) → save(남기기).
"""
