"""한국어 편집 코치: 지원 서류에서 컨설턴트가 먼저 짚을 곳 찾기(review) · 서류 종류별 편집 안내 · 경험을 묻는 안내.

낱말을 금지하지 않고 점수도 매기지 않는다. '열정'이나 '소통'이 있다고 짚지 않고, 누구에게나 맞는 말을 걷어 냈을 때 남는 것이 없고
앞뒤 문장도 받쳐 주지 않을 때만 짚는다. 확실하지 않으면 짚지 않는다. 글은 바꾸지 않고, AI를 부르지 않으며, 다른 모듈에 기대지 않는다.
쓰는 법은 방법/양식/글의흐름.json, 숫자가 기록과 맞는지는 number_check 가 본다. 여기서는 둘 다 다시 하지 않는다.
"""
import collections
import functools
import re
import unicodedata

KINDS = ("cover", "resume", "portfolio", "career", "project")
MAX_FINDINGS = 6
_PER_CODE = 2          # 같은 지적은 두 곳까지만 보인다
_MAX_CHARS = 100_000   # 이보다 긴 글은 앞부분만 본다(지원 서류는 길어도 수천 자다)
_MAX_SENTENCE = 600    # 이보다 긴 문장은 붙여 넣은 자료로 보고 길이만 본다

# 앞에 있는 것일수록 먼저 짚는다: 면접에서 바로 되물을 것 → 지원자가 보이지 않는 것 → 읽기 불편한 것
LABELS = {
    "role_scope": "본인 몫 확인",
    "overstatement": "과장된 표현",
    "promise": "근거 없는 효과 장담",
    "company_praise": "회사 칭찬",
    "bare_claim": "근거 없는 자평",
    "cliche": "내용 없는 상투어",
    "empty_pledge": "막연한 다짐",
    "incomplete_close": "사례 마무리 약함",
    "repeated_close": "같은 마무리 되풀이",
    "translationese": "꼬인 번역투",
    "repeat": "되풀이",
    "long_sentence": "긴 문장",
}

# ── 누구에게나 맞는 말 ── 있다고 틀린 말이 아니다. 문장에 이 말밖에 없을 때 지원자가 보이지 않는다
_COMMON = frozenset(
    "귀사 당사 회사 기업 조직 그룹 업계 산업 시장 사회 세계 국내 글로벌 분야 국가 현장 미래 비전 가치 이념 철학 인재상 목표 방향 방향성 문화 명성 위상 브랜드 경영 행보 기술 "
    "인재 사원 신입 신입사원 구성원 일원 사람 전문가 리더 동료 팀원 팀 고객 선배 상사 직원 지원자 모두 누구 누구나 남 남들 저희 우리 "
    "직무 업무 일 입사 지원 기회 역할 자리 위치 문제 해결 상황 환경 변화 난관 어려움 위기 한계 성과 결과 성공 실적 "
    "역량 능력 강점 장점 무기 자질 실력 지식 전공 학업 학교 대학 대학교 시절 재학 생활 경험 활동 과정 프로젝트 동아리 봉사 대외 아르바이트 인턴 인턴십 공모전 학생회 수업 시간 기간 "
    "소통 의사소통 커뮤니케이션 협업 협력 협동 팀워크 책임 책임감 성실 열정 끈기 도전 도전정신 창의 창의력 적극 긍정 리더십 배려 배려심 신뢰 정직 꼼꼼 꾸준 태도 자세 마음 마음가짐 정신 의지 마인드 "
    "전문성 분석력 사고력 적응력 친화력 추진력 실행력 집중력 판단력 통찰력 표현력 공감 유연 능동 주도 인성 성격 성품 인내 인내심 겸손 근면 자신감 호기심 존중 포용력 경청 "
    "기여 이바지 보탬 도움 성장 발전 도약 혁신 시너지 경쟁력 중요 중요성 필요 필요성 소중 보람 자부심 원동력 밑거름 밑바탕 초석 바탕 기반 토대 디딤돌 발판 주역 주인공 시야 안목 자기계발 자기개발 "
    "노력 최선 열심 최고 최대 일류 1위 선도 선두 굴지 계기 이유 동기 관심 흥미 꿈 포부 핵심 기본 필수 힘 몫 자산 "
    "맡은 주어진 무엇 빠른 포기 매출 이익 수익 생산성 효율 품질 만족 만족도 창출 극대화 향상 개선 증대 증가 상승 절감 "
    "항상 언제나 늘 언제든 언제든지 반드시 꼭 더 더욱 가장 매우 정말 진심 진심으로 누구보다 무엇보다 앞으로 끝까지 끊임없이 지속 꾸준히 열심히 묵묵히 함께 같이 또한 그리고 따라서 그래서 이처럼 이렇게 스스로 한층 단계 "
    "다양 여러 많은 수많은 폭넓은 모든 어떤 어떠한 새로운 좋은 큰 높은 넓은 깊은 진정 훌륭 남다른 끊임없는 귀중 값진 부족 여러가지 "
    "저 제 나 내 이 그 이러한 이런 그런 그러한 이번 저만 나만 수 것 점 및 등 후 때 위 중 속 안 한 잘 또 곳 분 못 될 통해 통하여 통한 위해 위하여 위한 대한 대해 대하여 의해 따라 해당 많이 크게 매사 바르게 밝은 자기 모습 존재 능숙 확실 원활 "
    "어린 어릴 주변 대한민국 시대 급변 실무 실패 초심 주인의식 패기 헌신 완수 보답 무장 병행 달성 적응 작은 나은 동안 깊이 빠르게 마음껏 어디서든 어디서나 낼".split())
_COMMON_MAX = max(map(len, _COMMON))
# 이름씨 뒤에 붙는 토씨와 '하다 · 되다'. '저울', '업무일지'처럼 다른 낱말이면 맞지 않는다
_TAIL = re.compile(
    r"(?:들|적|님|력|성|감|심|만|이|은|는|가|을|를|의|에|서|에게|께|와|과|도|으?로|까지|부터|처럼|보다|나|라|란|인|든|든지|며|고|자|써|뿐|기에|지만|다|였다|입니다|였습니다|이었습니다|이에요|예요"
    r"|[하되해했됐][가-힣]{0,8}|[한할함된될됨][가-힣]{0,4}|합니다|됩니다|시[키켜킬킨켰][가-힣]{0,8}|스러운|스럽게|있[가-힣]{0,6}|없[가-힣]{0,6}|드[리려릴][가-힣]{0,6}|받[가-힣]{0,6}){0,5}")
_COMMON_VERB = re.compile(
    r"(?:기르|길러|길렀|기를|키우|키워|키웠|키울|쌓[아았으을고는]|배우|배워|배웠|배울|배운|깨달|깨닫|느끼|느꼈|느낀|알게|다하|다해|다할|임하|임할|임해|나아가|나아갈|나가|이끌|이끄|이루|이뤄|이룰|이룬|만드는"
    r"|펼치|펼쳐|펼칠|발휘|거듭나|거듭날|생각|믿[고는습어으]|확신|자신|뛰어나|뛰어난|뛰어납|뛰어남|탁월|우수|남다르|남다릅|풍부|강하|강한|강합|강함|갖[추춘춰췄출고는]|겸비|보유|가지[고는]|가진|지니|지닌"
    r"|얻[은을었고]|넓[히혔힐혀]|높[이여일였]|올[리려릴렸]|끌어올|부합|적합|어울리|걸맞|준비된|인정받|살[리려릴]|힘쓰|힘쓸|애쓰|극복|이겨내|이겨낼|해내|해낼|자리매김|약속|다짐|감사|감명|감동|매료|존경"
    r"|이끌려|뽑아|주신|주시|드리|드릴|일하|일할|일했|근무|참여|수행|싶[은습어다]|않[고는을은습아]|아니라|안될|최선|주었|줬|만나|만들[어겠고]|두려워|대표하|발맞[추춰]|잃지|이어[지질져졌]|살아[오왔온]|가겠)[가-힣]{0,8}")
_LIGHT = re.compile(r"[하되있없](?:고|며|면|는|여|지|기|게|도록|던|자|면서|다|다고|다는|습니다|으며|으면|을|은|음|어|어서는?|어야|는데|겠[가-힣]{0,4}|였[가-힣]{0,4}|었[가-힣]{0,4})?"
                    r"|바|데|한다면?|할수록|해|해서|해야|했[가-힣]{0,4}|된다면?|됨|돼|돼서|됐[가-힣]{0,4}|합니다|됩니다|입니다")
_HANGUL = re.compile(r"[가-힣]+")
_WORD = re.compile(r"[가-힣A-Za-z0-9]+|\ue000+")

# ── 문장 나누기 ──
_LINE = re.compile(r"[^\r\n\x0b\x0c\u2028\u2029]+")
_CUT = re.compile(r"(?<=[.?!。])[\"'”’」』)\]]{0,3}\s+")
_BULLET = re.compile(r"\s*(?:[-–—•·▪■□●○◦*▶▷※✓✔→]+\s*|\d{1,2}[.)]\s+)")
_CLOSED = re.compile(r"(?:[.?!。:\"'”’」』)\]】>]|[다요음함임됨])\s*$")
_WRAPPED = 30          # 이만큼 긴 줄이 끝맺지 않고 끊겼으면 줄만 바뀐 한 문장으로 본다
_QUOTED = re.compile(r"\"[^\"\r\n]{1,80}\"|“[^”\r\n]{1,80}”|'[^'\r\n]{1,80}'|‘[^’\r\n]{1,80}’|「[^」\r\n]{1,80}」|『[^』\r\n]{1,80}』")
_CLUSTER = re.compile(r"[\s\S][\u0300-\u036f\u1160-\u11ff\u3099\u309a]*")

# ── 때와 끝맺음 ──
_SS = "".join(chr(0xAC00 + i * 28 + 20) for i in range(399)).replace("있", "").replace("겠", "")  # 받침이 ㅆ인 글자(했 · 었 · 렸 …)
_PAST = re.compile(r"[%s](?:습니다|다|고|으며|지만|는데|으나|던|기|어요|음)" % _SS)
_END = r"[.!。~\s]*$"
_FUTURE = re.compile(r"(?:겠(?:습니다|다|어요|음)|고 ?싶(?:습니다|다|어요|음)|고자 ?(?:합니다|한다|해요|함)|것(?:입니다|이다|이에요|임)|(?:목표|계획)(?:입니다|이다|임))" + _END)
_FIGURE = re.compile(r"\d[\d,.]* ?(?:%|퍼센트|초|분|건|명|회|번|배|ms|개|시간|일|주|개월|년|원|만|점|위|종|장|대|곳|페이지|줄)|절반|(?:한|두|세|네|다섯|여섯|열) ?(?:번|명|건|시간|달|배|곳|가지)")
_RESULT_FIGURE = re.compile(r"\d[\d,.]* ?(?:%|퍼센트|초|분|건|명|회|배|ms|개|시간)")

# ── 짚을 모양 ── 모양이 맞아도 누구에게나 맞는 말뿐이고 받쳐 주는 문장이 없어야 짚는다
_VIRTUE = re.compile(r"(?:소통|의사소통|커뮤니케이션|협업|협력|팀워크|문제 ?해결|공감) ?(?:능력|역량|력)?|책임감|성실[함성]?|열정|끈기|도전 ?정신|창의[력성]|적극성|리더십|배려심?|꼼꼼함?|꾸준함|전문성"
                     r"|(?:분석|사고|적응|친화|추진|실행|집중|판단|통찰|표현|포용)력|인내심|긍정적인 (?:마인드|태도|자세|성격)|역량|능력|강점|장점")
_CLAIM = re.compile(r"(?:(?:뛰어나|탁월하|우수하|강하|남다르|풍부하)(?:다|고 ?자부합니다)|뛰어납니다|탁월합니다|우수합니다|강합니다|남다릅니다|풍부합니다|자신 ?있습니다|자신이 ?있습니다|자신합니다|자부합니다"
                    r"|(?:강점|장점|무기|인재|사람)입니다|(?:갖추|보유하|겸비하|지니|가지)고 ?있습니다|갖추었습니다|갖췄습니다|겸비했습니다)" + _END)
_MY_STRENGTH = re.compile(r"(?:강점|장점|무기|경쟁력)[은는] ?[가-힣 ]{1,30}입니다" + _END)
_HEARSAY = re.compile(r"(?:성실|책임감|꼼꼼|긍정|적극|열정|사교|친화|리더십)[가-힣 ]{0,10}(?:다는|라는) (?:말|이야기|얘기|평가|평)[을를] ?(?:자주 |많이 |종종 )?(?:듣습니다|들어 ?왔습니다|들었습니다|받습니다|받아 ?왔습니다|받았습니다)" + _END)
_HEARD = re.compile(r"말|이야기|얘기|평|자주|종종|듣|들")
_CLAIM_NOTE = re.compile(r"(?:보유|겸비|우수|탁월|탁월함|뛰어남|강함|풍부|풍부함|인재|갖춤)" + _END)
_OTHERS = re.compile(r"(?:리더|사람|인재|기업|회사|귀사|당사|고객|동료|팀원|직무|업무)들?(?:은|는|이란|란) ")
_PRAISE = re.compile(r"(?:세계|글로벌|국내|대한민국|한국|업계|시장|산업|분야|시대)[가-힣]{0,2} ?[가-힣 ]{0,10}(?:최고|최대|1위|일류|굴지|선도|이끄|이끌|주도|앞서가|도약|뻗어|발돋움|대표하)[가-힣 ]{0,16}(?:기업|회사|그룹|귀사|당사|곳)")
_PRAISED = re.compile(r"귀사|당사|(?:기업|회사|그룹|곳)(?:입니다|이라고|이라 |이기에|이자|답게|이며|이다)|지원|입사|일하고 ?싶")
_MOVED = re.compile(r"(?:비전|가치|가치관|인재상|철학|이념|혁신|도전|행보|문화|정신|목표|성장|발전)[가-힣]{0,4} ?[가-힣 ]{0,8}(?:감명|감동|매료|공감|존경|반해|이끌려|매력)[가-힣 ]{0,16}(?:지원|입사|선택)")
_LESSON = re.compile(r"(?:배웠|배우게 ?되었|배울 ?수 ?있었|깨달았|깨닫게 ?되었|깨달을 ?수 ?있었|느꼈|느낄 ?수 ?있었|알게 ?되었|알게 ?됐|알 ?수 ?있었)(?:습니다|다|어요)" + _END)
_GROWN = re.compile(r"(?:길렀|키웠|쌓았|함양했|배양했|넓혔|갖추었|갖췄|성장했|성장하였|기를 ?수 ?있었|키울 ?수 ?있었|쌓을 ?수 ?있었|넓힐 ?수 ?있었|성장할 ?수 ?있었|갖추게 ?되었|성장시켜 ?주었|성장시켜 ?줬|살아 ?왔|노력해 ?왔|임해 ?왔)(?:습니다|다|어요)" + _END)
_GAINED = re.compile(r"(?:(?:능력|역량|실력|전문성)[을를] ?향상시켰|(?:자신감|보람|성취감|자부심|교훈)[을를] ?(?:얻었|얻을 ?수 ?있었|갖게 ?되었))(?:습니다|다|어요)" + _END)
_LUMPED = re.compile(r"다양|여러|수많은|많은|폭넓은|각종")
_MAXIM = re.compile(r"(?:(?:중요|필수|원동력|기본|핵심|밑거름|시작)[가-힣]{0,4} ?|(?:중요|필요|소중)한 것은 [가-힣 ]{1,14}?)(?:합니다|입니다|(?:이?라고|다고)? ?(?:생각합니다|믿습니다|확신합니다))" + _END)
_FAMILY = re.compile(r"(?:화목|평범|유복)한 (?:가정|집안)에서 [가-힣 ]{0,12}(?:태어|자라|자랐|성장)|(?:엄격|엄)하?(?:신|시고|고|지만|셨지만) ?[가-힣 ]{0,8}(?:아버지|부모님)[가-힣 ]{0,4} ?(?:자상|인자|따뜻)[가-힣 ]{0,12}(?:밑에서|아래에서|아래|슬하)")
_GRAND = re.compile(r"소통|협력|협업|끈기|이겨내|극복|결과|성과|성공|주인의식|기여|이바지|보탬|도움|성장|발전|도약|혁신|선도|이끌|이끄|인재|일원|구성원|전문가|사원|사람|최선|열심|노력|열정|성실|책임|도전|역량|능력|가치|미래|자세|태도|마음|무엇이든|신뢰|만족")
_NOT_EVIDENCE = re.compile(r"(?:귀사|당사)[는가] |지원(?:했|하였|하게 ?되었|하게 ?됐|을 ?결심)|" + _FAMILY.pattern)
_BEG = re.compile(r"뽑아만 ?주[신시]|뼈를 ?묻")
_GAIN = r"(?:매출|이익|수익|생산성|효율성?|불량률|품질|점유율|경쟁력|만족도?|원가|비용|성과|시너지|실적|수율)"
_RAISE = r"(?:높[이여일]|올[리려릴]|끌어올|향상|극대화|개선|줄[이여일]|낮[추춰출]|절감|창출|증대|늘[리려릴]|단축|보장)"
_PROMISE = re.compile(_GAIN + r"[가-힣0-9%A-Za-z ]{0,20}" + _RAISE + r"[가-힣 ]{0,10}(?:겠(?:습니다|다|어요)|것(?:입니다|이다)|수 ?있습니다|확신합니다|자신합니다|자신 ?있습니다|보장합니다)" + _END)
_HELPFUL = re.compile(r"(?:도움|보탬|기여|힘|자산|역할|성과|시너지)[가-힣]{0,3} ?[가-힣 ]{0,8}(?:될|할|낼|줄|발휘할|이어질) ?(?:것|수)[가-힣 ]{0,8}(?:확신|자신|믿|생각|입니다|습니다)[가-힣]{0,3}" + _END)
_SURE = re.compile(r"\d+ ?(?:%|퍼센트|배)|절반|두 ?배|세 ?배|반드시|무조건|확실히")
_MEASURED = re.compile(r"\d|절반|[두세]$|배로|%s|%s" % (_GAIN, _RAISE))
_VOWED = re.compile(r"(?:겠(?:습니다|다|어요)|(?:보장|확신|자신)합니다)" + _END)
_IF_USED = re.compile(r"(?:도입|적용|활용|사용|이용|상용화|설치)(?:하면|한다면|할 ?경우|하게 ?되면|된다면|되면| ?시(?:에는?)? )[^.?!\r\n]{0,50}(?:줄|높|향상|개선|절감|해소|해결|단축|극대화|예방)"
                      r"[^.?!\r\n]{0,14}(?:수 ?있(?:습니다|다|음|을 ?것)|것(?:입니다|이다|임)|기대(?:됩니다|된다|됨|할 ?수))(?!고|는)")
_EFFECT_NOW = re.compile(r"(?:편의성?|효율성?|생산성|만족도?|품질|경쟁력|정확도|편리함)[가-힣 ]{0,14}(?:극대화|향상|높[이여]|개선)[가-힣 ]{0,3}(?:합니다|한다|시킵니다|시킨다|입니다|함)" + _END)
_CHECKED = re.compile(r"측정|쟀|재어|재 ?보|시험|테스트|실험|검증|비교|견주|견줘|써 ?[본보봤]|사용해 ?[본보봤]|돌려 ?[본보봤]|설문|시범|운영(?:한|했|하며)")
_LEAP = re.compile(r"(?<![가-힣])(획기적|혁신적|비약적|폭발적|압도적|경이적|극적|눈부신|놀라운|엄청난)(?:으로|인)? ?[가-힣 ]{0,18}(?:향상|개선|성과|성장|증가|상승|단축|절감|감소|높[였이]|줄[였이었]|끌어올|달성|거두|거뒀|이뤄|이루)")
_PERFECT = re.compile(r"완벽(?:하게|히) ?(?:해결|처리|수행|소화|이해|파악|숙지|습득)(?:(?:했|하였)(?:습니다|다(?![가-힣])|으며|어요)|합니다|할 ?수 ?있습니다|하겠습니다)")
_ANYTHING = re.compile(r"(?:어떤|어떠한|모든|무슨)[가-힣 ]{0,10}(?:든지?|도|을|를) ?[가-힣 ]{0,8}(?:해낼|해결할|극복할|잘 ?할|적응할|소화할|처리할|이겨낼|감당할) ?(?:수 ?있(?:습니다|다)|자신|것입니다)")
_NOVICE = re.compile(r"(인턴|현장 ?실습생?|실습생|수습사원|수습|아르바이트생?|알바생?)(?:으로서?|로서?|이었지만|임에도|(?:을|를)? ?(?:하며|하면서|하던|근무|중|기간|때|시절|동안)|십 ?(?:기간|중|동안|때|에서))")
_WIDE = re.compile(r"(?:전사|회사 ?전체|부서 ?전체|전 ?사업부)[가-힣 ]{0,14}(?:구축|도입|개편|이끌|바꿨|바꾸|개선|주도)|(?:총괄|진두지휘)(?:했|하였|하며|하고)")
_EARNED = re.compile(r"(?:매출|영업이익|수익|점유율)[가-힣0-9%, ]{0,14}(?:올렸|높였|끌어올렸|증가시켰|성장시켰|늘렸|향상시켰|견인했)")
_NARROWED = re.compile(r"제가 ?맡|맡[은아았]|담당한|직접|도와|도우|도왔|보조|함께|같이")
_TEAM_DID = re.compile(r"(?:(?:저희|우리)(?: ?(?:팀|조|동아리|연구실|부서|학회|학생회))?[은는이가]|(?<![가-힣])팀[은이]|팀원들?과 (?:함께|같이|힘을)) [가-힣0-9A-Za-z,%'\" \ue000]{0,60}"
                       r"(?:(?:수상|우승|달성|성공|완성|출시|완료)[을를]? ?(?:했|하였|할 ?수 ?있었)|(?:대상|최우수상?|금상|1등|1위)[을를]? ?(?:수상|차지|받았|했|기록)|이뤄 ?냈|이뤘|이루었|거두었|거뒀)")
_TEAMWORK = re.compile(r"팀 ?프로젝트|조별 ?(?:과제|프로젝트)|(?:\d{1,2}|[두세네]|다섯|여섯) ?(?:인|명)(?:으로|이|의|이서)? ?(?:한 )?(?:팀|구성|공동|협업)[가-힣]{0,3}|공동 ?(?:개발|작업|연구|수행)")
_MINE = re.compile(r"제가|저는|저도|저의|저에게|제 (?:역할|몫|담당|파트)|내가|나는|내 (?:역할|몫)|직접|맡[았아은고기음]|담당|혼자|본인|단독|주도|역할|기여|파트|리더|리드|팀장|조장|이끌|총괄|(?<![A-Za-z])P[ML](?![A-Za-z])|개인 ")

_ACT_NOUN = "분석|조사|검토|점검|개선|관리|평가|검증|확인|연구|파악|측정|수정|보완|비교|정리|검사|설계|개발|테스트|학습"
_STACKED = {"되어": "되다", "보여": "보이다", "쓰여": "쓰이다", "잊혀": "잊히다", "불려": "불리다", "나뉘어": "나뉘다", "놓여": "놓이다", "쌓여": "쌓이다", "담겨": "담기다", "닫혀": "닫히다",
            "짜여": "짜이다", "묶여": "묶이다", "잠겨": "잠기다", "읽혀": "읽히다", "막혀": "막히다"}
_TWICE_PASSIVE = re.compile(r"[가-힣]{0,6}?(%s)(?:지[는고며기게면던]|지도록|진다?|질|집니다|져서?|졌[가-힣]{1,3})(?![가-힣])" % "|".join(sorted(_STACKED, key=len, reverse=True)))
_ABOUT_DOING = re.compile(r"([가-힣A-Za-z0-9]{1,20})에 ?대(?:한|하여|해) ?(%s)(?:을|를) ?(?:진행|수행|실시)(?:하[가-힣]{1,6}|했[가-힣]{0,4}|해|함|한)?" % _ACT_NOUN)
_IN_DOING = re.compile(r"([가-힣]{0,10}[함됨])에 ?있어서?는?(?=[ ,])")
_TO_ME = re.compile(r"(?:(?<=[은는,] )|^)(저|나|저희|우리)에게 ?있어서?는?(?=,| (?!보))")
_CAUSE = re.compile(r"([가-힣]{1,10}?)(?:으로|로) 하여금")
_BY_WHOM = re.compile(r"(저희|저|팀원들|팀원|우리)에 ?의(?:해|하여) ?[가-힣 ]{0,12}(?:되었|됐|된|되는|졌|진)[가-힣]{0,4}")
_POSSIBLE = re.compile(r"[가-힣]{1,10}[는은] ?것이 ?가능(?:했습니다|하였습니다|합니다|했다|하다|해졌습니다)")
_OF_CHAIN = re.compile(r"(?<![가-힣])(?:[가-힣]{0,7}(?<![회논협강문정합동건주유의])의 ){3}[가-힣]+")

_LINK_END = re.compile(r"[가-힣]{0,12}(?:[%s]고|[%s]으며|하고|하며|이며|지만|는데|인데|면서|아서|어서|여서|해서|하여|기에|므로|도록|때문에)(?=,? )" % (_SS, _SS))
_LONG, _LONG_LINKS, _TOO_LONG = 130, 4, 190
_DATED = re.compile(r"(?:19|20)\d\d ?[.년/-]")

# 덕목마다 그것이 드러날 장면이 다르다. 위에서부터 맞는 것 하나로 묻는다
_PROBES = (
    ("소통|커뮤니케이션|공감|친화", "서로 말이 엇갈렸던 일에서 무엇으로 뜻을 맞췄나요?"),
    ("협업|협력|팀워크|배려|포용", "함께한 일에서 내가 맡아 끝낸 부분은 무엇인가요?"),
    ("책임감|성실|끈기|꾸준|인내", "그만둬도 됐는데 끝까지 붙들었던 일은 무엇인가요?"),
    ("꼼꼼|분석|판단|통찰|사고|전문성", "남들이 지나친 것을 무엇을 보고 알아냈나요?"),
    ("리더십|추진|실행|적극", "의견이 갈렸을 때 무엇을 기준으로 정했나요?"),
    ("열정|도전|창의", "익숙한 방법을 두고 굳이 다른 방법을 골랐던 일은 무엇인가요?"),
    ("적응", "처음 맡은 일에서 가장 먼저 익힌 것은 무엇이었나요?"),
    ("문제", "남들보다 먼저 문제라고 알아본 일은 무엇인가요?"),
    ("", "이 말을 믿게 해 줄 일 하나는 무엇인가요?"),
)


class _Sentence:
    """문장 하나와 그 자리. body 는 따옴표 안을 가린 글이다(남의 말이나 이름을 지원자의 말로 읽지 않는다). 길이와 자리는 원문과 같다."""

    def __init__(self, text: str, start: int, end: int, line: int):
        self.start, self.end, self.line = start, end, line
        self.raw = text[start:end]
        self.body = re.sub(r"\s", " ", _QUOTED.sub(lambda m: "\ue000" * len(m.group()), self.raw))

    @functools.cached_property
    def own(self) -> list:
        """누구에게나 맞는 말을 걷어 내고 남은 낱말."""
        return [w for w in _WORD.findall(self.body) if not _is_common(w)]

    @functools.cached_property
    def did(self) -> bool:
        """지원자에게 실제로 있었던 일을 말하는가. 집안 소개, 회사가 한 일, 지원했다는 말은 아니다."""
        return len(self.own) >= 2 and bool(_PAST.search(self.body) or _FIGURE.search(self.body)) and not _NOT_EVIDENCE.search(self.body)

    @functools.cached_property
    def plans(self) -> bool:
        """무엇을 할지 구체적으로 말하는 다짐인가."""
        return len(self.own) >= 2 and bool(_FUTURE.search(self.body))


def _is_common(word: str) -> bool:
    if len(word) > 20 or not _HANGUL.fullmatch(word) and not word.startswith("1위"):
        return False
    rest = word
    for _ in range(4):  # '문제해결능력을' 처럼 붙여 쓴 말도 하나씩 떼어 본다
        size = next((k for k in range(min(_COMMON_MAX, len(rest)), 0, -1) if rest[:k] in _COMMON), 0)
        if not size:
            break
        rest = rest[size:]
        if _TAIL.fullmatch(rest):
            return True
    return bool(_LIGHT.fullmatch(word) or _COMMON_VERB.fullmatch(word))


def _composed(text: str) -> tuple:
    """(글자를 모은 글, 모은 글자마다의 원래 자리). 맥에서 자모로 풀린 글도 같은 규칙으로 보고 원문의 자리로 답한다."""
    if unicodedata.is_normalized("NFC", text):
        return text, None
    pieces, places = [], []
    for m in _CLUSTER.finditer(text):
        piece = unicodedata.normalize("NFC", m.group())
        pieces.append(piece)
        places += [m.start()] * len(piece)
    return "".join(pieces), places + [len(text)]


def _sentences(text: str, kind: str) -> list:
    """문장들. 자소서에서 문장 가운데 줄만 바뀐 곳은 잇고, 다른 서류는 줄마다 따로 본다."""
    blocks, before = [], None
    for m in _LINE.finditer(text):
        if not m.group().strip():
            continue
        wrapped = (kind == "cover" and before and text[before.end():m.start()] in ("\n", "\r\n", "\r") and len(before.group()) >= _WRAPPED
                   and not _CLOSED.search(before.group()[-8:]) and not _BULLET.match(m.group()))
        if wrapped:
            blocks[-1][1] = m.end()
        else:
            blocks.append([m.start(), m.end()])
        before = m
    found = []
    for line, (start, end) in enumerate(blocks):
        bullet = _BULLET.match(text, start, end)
        at = bullet.end() if bullet else start
        for following in [m.end() for m in _CUT.finditer(text, at, end)] + [end]:
            piece = text[at:following]
            head, tail = at + len(piece) - len(piece.lstrip()), at + len(piece.rstrip())
            if tail - head >= 4 and re.search("[가-힣]", piece):
                found.append(_Sentence(text, head, tail, line))
            at = following
    return found


def _josa(word: str, closed: str, opened: str) -> str:
    """받침이 있으면 closed, 없으면 opened. 한글로 끝나지 않으면 둘 다 적는다."""
    last = word[-1:]
    if not "가" <= last <= "힣":
        return "%s(%s)" % (closed, opened)
    return closed if (ord(last) - 0xAC00) % 28 else opened


def _subject(who: str) -> str:
    return {"저": "제가", "나": "내가"}.get(who) or who + _josa(who, "이", "가")


def _near(sentences: list, i: int, before: int, after: int, kind: str) -> list:
    """앞뒤 문장. 자소서가 아니면 줄마다 다른 일이라 같은 줄에서만 찾는다."""
    around = sentences[max(0, i - before):i] + sentences[i + 1:i + 1 + after]
    return around if kind == "cover" else [s for s in around if s.line == sentences[i].line]


def _named(own: list, body: str) -> bool:
    """남은 말이 '○○의 발전' 같은 이름 하나뿐인가."""
    return len(own) == 1 and bool(re.search(re.escape(own[0]) + r" (?:함께 |같이 )?(?:발전|성장|일원|구성원|인재|미래|도약|가치|비전|경쟁력|매출|생산성|품질)", body))


# ── 문장 하나에 지적 하나 ──
# ‘동료와 명단과 신청서를 대조’처럼 함께 일한 사람과 대조 대상을 한 줄로 읽게 되는 경우.
# 동료끼리의 나열, 직접 인용, 줄을 건넌 구절, 이미 구분해 쓴 표현은 제외한다.
_COLLEAGUE = r"(?:동료|팀원|조원|선배|후배|친구|직원|담당자|선생님|교수님|팀장|연구원)들?"
_WITH_OBJECTS = re.compile(
    rf"(?<![가-힣])({_COLLEAGUE}[과와]) +(?!{_COLLEAGUE}[과와] )"
    rf"[가-힣]{{2,12}}[과와] +(?:[가-힣]{{1,10}} +)?(?!{_COLLEAGUE}[을를] )"
    r"[가-힣]{2,12}[을를] +(?:직접 +)?(?:대조|비교|검토|점검|확인|맞춰|맞추|견줘|견주)")


def companion_notice(text: str):
    """한 문장 안에서 함께한 사람과 작업 대상을 분리하도록 안내한다. 본문은 그대로 둔다."""
    plain = unicodedata.normalize("NFC", text[:_MAX_CHARS])
    found = _WITH_OBJECTS.search(_QUOTED.sub("\ue000", plain))
    if not found:
        return ""
    who = found.group(1)
    return (f"‘{who}’ 뒤에 ‘와·과’가 또 나와 누구와 무엇을 살폈는지 구분하기 어려워요. "
            f"같이 한 일이라면 ‘{who} 함께’로 적고 살핀 대상을 이어 주세요.")


def _role(s, i, sentences, kind):
    body = s.body
    novice = _NOVICE.search(body)
    earned = _EARNED.search(body) and len([w for w in s.own if not _MEASURED.match(w)]) <= 2  # 어떻게 올렸는지가 함께 있으면 두고 본다
    if novice and (earned or _WIDE.search(body)) and not _NARROWED.search(body):
        return "%s 맡기에는 넓은 범위라 면접에서 되묻기 쉬워요. 이 가운데 직접 한 일은 어디까지였나요?" % _subject(novice.group(1))
    if kind == "cover" and _TEAM_DID.search(body) and _PAST.search(body):
        if not any(_MINE.search(x.body) for x in sentences[max(0, i - 3):i + 4]):
            return "팀이 해낸 일만 보이고 내 몫이 보이지 않아요. 그 결과에 닿기까지 내가 맡아 한 일은 무엇인가요?"
    return companion_notice(s.raw)


def _overstated(s, i, sentences, kind):
    body = s.body
    leap = _LEAP.search(body)
    if leap and not re.search("귀사|당사|회사[는가의]|기업[은이의]", body) and (_PAST.search(body, leap.start()) or kind != "cover" and not _FUTURE.search(body)):
        if not any(_FIGURE.search(x.body) for x in [s] + _near(sentences, i, 1, 1, kind)):
            return "‘%s’만으로는 얼마나 달라졌는지 알 수 없어요. 이 말을 빼 보세요. 바꾸기 전과 뒤에 확인한 차이가 있으면 그것을 적고, 없으면 한 일까지만 적어도 돼요." % leap.group(1)
    if _PERFECT.search(body):
        return "‘완벽’이라고 쓰면 예외를 되묻기 쉬워요. 어디까지 확인했는지 그 범위로 바꿔 적어 보세요."
    if _ANYTHING.search(body) and len(s.own) <= 1:
        return "무엇이든 된다는 말은 확인할 길이 없어요. 실제로 풀어 본 일 가운데 이 직무와 가장 가까운 것은 무엇인가요?"
    return ""


def _promised(s, i, sentences, kind):
    body = s.body
    if _PROMISE.search(body):
        left = [w for w in s.own if not _MEASURED.match(w)]  # 숫자와 지표 이름은 방법이 아니다
        if _SURE.search(body) and _VOWED.search(body) and len(left) <= 1:
            return "아직 해 보지 않은 결과를 약속하고 있어요. 약속 대신, 비슷하게 바꿔 본 일에서 무엇이 달라졌는지 적을 수 있나요?"
        if (not left or _named(left, body)) and not any(x.plans for x in _near(sentences, i, 2, 2, kind)):
            return "무엇을 해서 그렇게 만들지가 빠져 있어요. 해 본 일 가운데 이 직무에서도 쓸 수 있는 방법 하나는 무엇인가요?"
    if _HELPFUL.search(body) and (not s.own or _named(s.own, body)) and not any(x.plans for x in _near(sentences, i, 2, 2, kind)):
        return "어디에 도움이 되는지 읽는 사람이 짐작해야 해요. 이 직무가 늘 하는 일 가운데 어느 일에 쓰이나요?"
    if kind == "cover":
        untried = _IF_USED.search(body) and not any(x.did for x in _near(sentences, i, 2, 2, kind))
    else:
        untried = kind != "resume" and (_IF_USED.search(body) or _EFFECT_NOW.search(body))
    if untried:
        if not any(_CHECKED.search(x.body) or _RESULT_FIGURE.search(x.body) for x in sentences):
            return "써 보거나 재 본 이야기가 없어 효과를 믿기 어려워요. 실제로 확인한 것이 없다면 ‘아직 확인하지 못했다’고 적어 보세요."
    return ""


def _praised(s, i, sentences, kind):
    body = s.body
    wishes = _FUTURE.search(body) and not re.search("일하고 ?싶|입사하고 ?싶", body)  # 무엇이 되겠다는 다짐은 _pledged 가 본다
    if wishes or body.endswith("?") or len(s.own) > 2:
        return ""
    following = sentences[i + 1] if i + 1 < len(sentences) else None
    if _PRAISE.search(body) and _PRAISED.search(body):
        if following and following.did and re.match("특히|그중|그 가운데|그 중", following.body):
            return ""
    elif not _MOVED.search(body) or len(s.own) > 1 or any(x.did or x.plans for x in _near(sentences, i, 0, 2, kind)):
        return ""
    return "다른 회사 이름을 넣어도 그대로 읽혀요. 이 회사의 제품이나 공고에 적힌 일 가운데 내 경험과 닿은 것 하나는 무엇인가요?"


def _claimed(s, i, sentences, kind):
    body = s.body
    virtues = [m.group() for m in _VIRTUE.finditer(body)]
    virtue = next((v for v in virtues if v not in ("강점", "장점", "역량", "능력")), "")
    listed = kind != "cover" and len(set(virtues)) >= 3 and not _PAST.search(body)
    shaped = _CLAIM.search(body) or _MY_STRENGTH.search(body) or listed or kind != "cover" and _CLAIM_NOTE.search(body)
    if _HEARSAY.search(body) and all(_HEARD.match(w) for w in s.own) and not any(x.did for x in _near(sentences, i, 2, 2, kind)):
        return "누가 무엇을 보고 한 말인지 없어 그대로 믿기 어려워요. 그 말을 들은 날 하고 있던 일은 무엇이었나요?"
    if not shaped or s.own or _OTHERS.search(body) or not (virtues or "인재" in body):
        return ""
    if any(x.did for x in _near(sentences, i, 2, 2, kind)):
        return ""
    probe = next(ask for words, ask in _PROBES if re.search(words, virtue))
    if not virtue:
        return "스스로 매긴 평가라 그대로 믿기 어려워요. " + probe
    return "‘%s’%s 말만 있고 그것을 보여 주는 일이 없어요. %s" % (virtue, _josa(virtue, "이라는", "라는"), probe)


def _worn(s, i, sentences, kind):
    body = s.body
    if _FAMILY.search(body):
        return "집안 소개로는 지원자가 어떻게 일하는지 보이지 않아요. 지금의 일하는 버릇을 만든 일 하나는 무엇인가요?"
    if s.own:
        return ""
    if (_LESSON.search(body) or _GROWN.search(body) or _GAINED.search(body)) and not any(x.did or x.plans for x in _near(sentences, i, 0, 2, kind)):
        if _LUMPED.search(body):
            return "여러 경험을 한 문장에 묶어 어떤 일이었는지 보이지 않아요. 하나만 고른다면 어떤 일인가요?"
        return "얻은 점을 말하는 데서 멈춰 있어요. 그 뒤로 일하는 방식에서 실제로 바꾼 것 하나는 무엇인가요?"
    if _MAXIM.search(body) and not any(x.did for x in _near(sentences, i, 2, 2, kind)):
        return "누구나 할 수 있는 말이라 지원자가 보이지 않아요. 이렇게 생각하게 된 일은 무엇이었나요?"
    return ""


def _pledged(s, i, sentences, kind):
    body = s.body
    empty = _FUTURE.search(body) and _GRAND.search(body) and (not s.own or _named(s.own, body)) and not any(x.plans for x in _near(sentences, i, 2, 2, kind))
    if not empty and not _BEG.search(body):
        return ""
    if kind != "cover":
        return "다짐만 있어 읽고 나서 남는 것이 없어요. 이 줄에 대신 적을 만한 해 본 일은 무엇인가요?"
    return "무엇을 하겠다는 말인지 보이지 않아요. 입사해서 가장 먼저 맡아 보고 싶은 일은 무엇인가요?"


_RULES = (("role_scope", _role), ("overstatement", _overstated), ("promise", _promised), ("company_praise", _praised),
          ("bare_claim", _claimed), ("cliche", _worn), ("empty_pledge", _pledged))


def _twisted(s) -> list:
    """꼬인 번역투: (시작, 끝, 고칠 말)."""
    out = []
    for m in _TWICE_PASSIVE.finditer(s.body):
        stem = m.group(1)
        out.append((m, "피동이 두 번 겹쳤어요. ‘%s지다’ 대신 ‘%s’로 써 보세요." % (stem, _STACKED[stem])))
    for m in _ABOUT_DOING.finditer(s.body):
        thing, act = m.group(1), m.group(2)
        out.append((m, "‘%s%s %s하다’처럼 한 일을 바로 써 보세요." % (thing, _josa(thing, "을", "를"), act)))
    out += [(m, "‘%s에 있어’ 대신 ‘~할 때’로 풀어 써 보세요." % m.group(1)) for m in _IN_DOING.finditer(s.body)]
    out += [(m, "‘있어’를 빼고 ‘%s에게’만 써도 뜻이 같아요." % m.group(1)) for m in _TO_ME.finditer(s.body)]
    for m in _CAUSE.finditer(s.body):
        out.append((m, "‘%s ~하도록’처럼 누가 무엇을 했는지 바로 써 보세요." % _subject(m.group(1))))
    for m in _BY_WHOM.finditer(s.body):
        out.append((m, "한 사람이 뒤로 숨어 있어요. ‘%s ~했습니다’처럼 그 일을 한 사람을 앞에 세워 보세요." % _subject(m.group(1))))
    out += [(m, "‘~하는 것이 가능했습니다’는 ‘~할 수 있었습니다’로 줄여 보세요.") for m in _POSSIBLE.finditer(s.body)]
    out += [(m, "‘의’가 세 번 이어져 무엇이 중심인지 헷갈려요. 하나는 ‘무엇을 했다’로 풀어 보세요.") for m in _OF_CHAIN.finditer(s.body)]
    return [(s.start + m.start(), s.start + m.end(), advice) for m, advice in out]


def _repeated(text: str, sentences: list, kind: str) -> list:
    out, seen = [], set()
    for s in sentences:
        key = re.sub(r"[\W_]+", "", s.raw)
        if len(key) < 15 or _DATED.search(s.raw):
            continue
        if key in seen:
            out.append((s.start, s.end, "앞에 똑같은 문장이 있어요. 한쪽을 지우고 앞뒤가 이어지는지 읽어 보세요."))
        seen.add(key)
    if kind != "cover":  # 이력서와 포트폴리오는 같은 말을 맞춰 쓰는 것이 자연스럽다
        return out
    for a, b, c in zip(sentences, sentences[1:], sentences[2:]):
        if all(re.match(r"저는\s", x.raw) for x in (a, b, c)):
            out.append((c.start, c.start + 2, "세 문장이 내리 ‘저는’으로 시작해요. 이 문장은 ‘저는’을 빼고 앞 문장에서 나온 말로 시작해 보세요."))
            break
    lessons = [i for i, s in enumerate(sentences) if _LESSON.search(s.body)]
    for a, c in zip(lessons, lessons[2:]):
        if c - a < 8:
            out.append((sentences[c].start, sentences[c].end, "배운 점이 가까이에서 세 번 나와요. 다음 행동을 실제로 바꾼 것 하나만 남긴다면 어느 것인가요?"))
            break
    words = [(m.group(), m.start(), m.end()) for m in re.finditer(r"[가-힣A-Za-z0-9]+", text)]
    places = collections.defaultdict(list)
    for a, b, c in zip(words, words[1:], words[2:]):
        if a[2] + 1 == b[1] and b[2] + 1 == c[1] and text[a[2]] == text[b[2]] == " " and 6 <= c[2] - a[1] - 2 <= 40 and re.search("[가-힣]", a[0]):
            places[a[0], b[0], c[0]].append((a[1], c[2]))
    for phrase, spots in places.items():
        close = next((z for x, z in zip(spots, spots[2:]) if z[0] - x[0] <= 600), None)
        if close:
            out.append((close[0], close[1], "‘%s’ 같은 말이 가까이에서 세 번 나와요. 이번 것은 빼거나 앞에서 나온 내용을 받아 시작해 보세요." % " ".join(phrase)))
            break
    return out


def _stretched(s, kind: str) -> list:
    """긴 문장: 끊을 수 있는 자리까지를 가리킨다."""
    size = s.end - s.start
    if size < _LONG or "http" in s.raw or s.raw.count(",") >= 6 or len(re.findall("[가-힣]", s.raw)) < size // 2:  # 주소, 도구 목록, 코드
        return []
    links = [m for m in _LINK_END.finditer(s.body)]
    if size < _TOO_LONG and len(links) < _LONG_LINKS:
        return []
    aim = min(size // 2, 90)
    cut = min((m for m in links if 25 <= m.end() <= 140), key=lambda m: abs(m.end() - aim), default=None)
    if cut:
        word = s.raw[cut.start():cut.end()]
        after = "뒤에는 그래서 한 일만 남기면 한 번에 읽혀요." if kind == "cover" else "한 줄에 한 일만 두면 훑어 읽기 쉬워요."
        return [(s.start, s.start + cut.end(), "한 문장이 %d자예요. ‘%s’에서 문장을 한 번 끝내 보세요. %s" % (size, word, after))]
    stop = s.raw.rfind(" ", 25, 100)
    return [(s.start, s.start + (stop if stop > 0 else min(size, 100)), "한 문장이 %d자예요. 꼭 남길 일 하나를 정하고 나머지는 다음 문장으로 옮겨 보세요." % size)]


def _team_only(sentences: list) -> list:
    """이력서와 포트폴리오에서 함께 한 일이라고만 하고 글 어디에도 본인 몫이 없을 때."""
    if any(_MINE.search(s.body) for s in sentences):
        return []
    for s in sentences:
        m = _TEAMWORK.search(s.body)
        if m:
            return [(s.start + m.start(), s.start + m.end(), "함께 한 일인 것은 알겠는데 내 몫이 보이지 않아요. 이 가운데 직접 맡은 부분은 무엇인가요?")]
    return []


_BARE_HANDOFF_END = re.compile(
    r"(?:(?:보고|전달|인계|공유|요청|제출|정리|적용|완료|마무리)(?:했|하였)"
    r"|넘겼|맡으셨|맡겼|마쳤|종료(?:됐|되었))(?:습니다|다|어요|음)?" + _END
)
_CHANGE_PREDICATES = (
    r"(?:개선|단축|향상|해결|감소|증가|안정화|도입|채택|선정)"
    r"(?:했|됐|하였|되었|[한된]\s*(?:뒤|후|다음|상태))"
    r"|수상했|줄였|줄어들|높였|늘었|낮췄|달라졌|끊기지\s*않|(?:유지|운영)되고"
)
_LEARNING_STEMS = r"배웠|깨달았|실감했|(?:기준|원칙)을\s*세웠|체득했|느꼈"
_LEARNING_END = re.compile(r"(?:" + _LEARNING_STEMS + r")(?:습니다|다|어요|음)?" + _END)
_CLOSE_PAYOFF = re.compile(
    r"(?:" + _CHANGE_PREDICATES + "|" + _LEARNING_STEMS + r"|세웠|삼았|기여하겠|발휘하겠|살리겠)"
    r"|\d+\s*(?:%|배|건|명|시간|분|초|원)[^.!?;]{0,40}"
    r"(?:줄|늘|높|낮|단축|개선|향상|절감|감소|증가|달성|확보)"
    r"(?:였|었|였고|였으며|었고|인|은|해|하[여고며였]|했|돼|되[어었고며]|됐)"
)
_LINE_BREAK = r"(?:\r\n|\r(?!\n)|\n)"
_BLANK_LINE = re.compile(_LINE_BREAK + r"[ \t]*" + _LINE_BREAK + r"|\u2029")


def _experience_paragraphs(text: str, sentences: list):
    """앞 문장에 경험의 행동이나 관찰이 있는 문단을 찾는다."""
    group = []
    for sentence in sentences:
        if group and _BLANK_LINE.search(text[group[-1].end:sentence.start]):
            if any(s.did for s in group[:-1]):
                yield group
            group = []
        group.append(sentence)
    if any(s.did for s in group[:-1]):
        yield group


def _incomplete_closes(text: str, sentences: list, kind: str) -> list:
    """자소서 경험 문단이 변화·체득 기준 없이 보고·이양으로 끝나면 짚는다."""
    if kind != "cover":
        return []
    return [
        (last.start, last.end,
         "경험 문단이 작업 종료·보고에서 뚝 끊겼어요. 이 행동으로 달라진 상태(결과)나 여기서 세운 나만의 일하는 기준을 한 문장 덧붙여 마무리해 보세요.")
        for group in _experience_paragraphs(text, sentences)
        if _BARE_HANDOFF_END.search((last := group[-1]).body) and not _CLOSE_PAYOFF.search(last.body)
    ]


def _repeated_close(text: str, sentences: list, kind: str) -> list:
    if kind != "cover":
        return []
    learned = [group[-1] for group in _experience_paragraphs(text, sentences)
               if _LEARNING_END.search(group[-1].body)]
    if len(learned) < 2:
        return []
    last = learned[1]
    return [(last.start, last.end,
             "경험 문단 둘 이상이 모두 ‘배운 점·기준’으로 비슷하게 끝나요. 한 문단은 확인된 수치나 전후 변화로 담백하게 닫아 보세요.")]


def review(text: str, kind: str = "cover") -> list:
    """짚을 곳을 글에 나온 차례로 최대 6개. 자리(start · end)는 파이썬 글자 자리라 text[start:end] 가 excerpt 와 같다. 모르는 kind 는 자소서로 본다."""
    if not isinstance(text, str) or not text.strip():
        return []
    kind = kind if kind in KINDS else "cover"
    whole, places = _composed(text[:_MAX_CHARS])
    sentences = _sentences(whole, kind)
    found = []
    if kind != "cover":
        found += [("role_scope", *spot) for spot in _team_only(sentences)]
    for i, s in enumerate(sentences):
        found += [("long_sentence", *spot) for spot in _stretched(s, kind)]
        if s.end - s.start > _MAX_SENTENCE:
            continue
        for code, rule in _RULES:
            advice = rule(s, i, sentences, kind)
            if advice:
                found.append((code, s.start, s.end, advice))
                break
        found += [("translationese", *spot) for spot in _twisted(s)]
    found += [("repeat", *spot) for spot in _repeated(whole, [s for s in sentences if s.end - s.start <= _MAX_SENTENCE], kind)]
    found += [("incomplete_close", *spot) for spot in _incomplete_closes(whole, sentences, kind)]
    found += [("repeated_close", *spot) for spot in _repeated_close(whole, sentences, kind)]
    return [_finding(text, places, *f) for f in _pick(found)]


def _pick(found: list) -> list:
    """겹치는 곳은 먼저 짚을 것 하나만 남기고, 종류가 고루 보이게 골라 글의 차례로 놓는다."""
    order = list(LABELS)
    kept, nth = [], collections.Counter()
    for f in sorted(found, key=lambda f: (order.index(f[0]), f[1])):
        if nth[f[0]] < _PER_CODE and all(f[2] <= k[1] or k[2] <= f[1] for _, k in kept):
            kept.append((nth[f[0]], f))
            nth[f[0]] += 1
    kept.sort(key=lambda k: k[0])
    return sorted((f for _, f in kept[:MAX_FINDINGS]), key=lambda f: f[1])


def _finding(text: str, places, code: str, start: int, end: int, advice: str) -> dict:
    if places:
        start, end = places[start], places[end]
    return {"code": code, "label": LABELS[code], "excerpt": text[start:end], "start": start, "end": end, "advice": advice}


# ── AI 에게 주는 안내 ──
# 수치 표의 성과와 사용자가 글로 밝힌 담당 범위를 구분한다. 새 수치의 확인 상태는 서버만 다룬다.
RESULT_SCOPE_RULE = (
    "결과의 범위를 정하는 대상·기간·원인·시험 조건을 결과와 함께 남긴다. "
    "두 문장을 합칠 때 ‘그 뒤’를 ‘덕분에’나 ‘~해 줄였다’로 바꾸지 않는다. "
    "누가 제안·결정·실행했는지, 누가 본 변화인지 기록대로 쓴다. "
    "결과만 보고 내가 했거나 직접 봤다고 보태지 않는다. 내 몫이 불분명해 답을 쓸 수 없을 때만 그 한 가지를 묻는다."
)

QUANTITY_RULE = (
    "성과 수치는 해당 경험의 숫자 표에서 확인되어 그대로 공개할 수 있는 값만 쓴다. "
    "맡은 범위가 드러나는 기간·함께 일한 인원·직접 만든 개수는 작성자가 글에 명시하거나 바로잡은 표현과 단위를 그대로 살린다. "
    "확인 필요, 비공개, 비율만 허용한 원수치, 불확실하거나 뺄 값은 어느 경우에도 쓰지 않는다. "
    "인원이나 기간을 합산하거나 환산하지 않는다."
)

_KEEP = ("정해 준 짜임, 이음 규칙, 답하는 모양과 칸 이름은 그대로 두고, 고치는 부탁이면 부탁받은 곳에만 적용한다. 숫자는 확인된 값과 단위 그대로만 쓴다. "
         "기록에 없는 까닭, 마음, 성과는 채우지 말고 본문 밖에서 묻는다. 네 글은 사용자가 받기 전까지 초안이며, 새로 쓴 말을 본인의 사실로 다루지 않는다.")
# 사용자가 구성을 고르지 않았을 때만 정해 주는 차례. 고른 구성과 함께 보내면 두 순서가 겨룬다.
_ORDER = {
    "resume": "무엇을 다뤄 어떻게 바꿨는지를 앞에, 확인된 결과를 뒤에 둔다. ",
    "portfolio": "제목은 바꾼 대상과 선택을 짧게 드러낸다. ",
}
_BRIEFS = {
    "cover": "자소서 편집: 이름만 바꾸면 남의 글이 되는 문장을 찾아 기록에 있는 이 사람의 선택이나 행동으로 바꾸고, 바꿀 것이 없으면 뺀다. "
             "망설였거나 버린 방법이 기록에 있으면 고른 까닭과 한 문장으로 잇는다. 함께 한 일은 본인이 맡은 데까지만 ‘제가’로 쓰고, 결과는 그 행동이 바꾼 것까지만 말한다. 상황, 행동, 결과를 칸 채우듯 늘어놓지 않는다.",
    "resume": "이력서 편집: 한 줄에 한 일만 둔다. " + _ORDER["resume"] + "‘적극 참여’, ‘원활한 소통’ 자리에는 다룬 대상, 쓴 도구, 고른 기준을 적는다. "
              "공고와 닿는 일을 위로 올리되 직함, 기간, 맡은 범위는 넓히지 않는다. 팀 성과에는 본인 몫을 붙이고, 숫자가 없으면 기록에 있는 달라진 상태를 적고, 그것도 없으면 한 일에서 끝낸다.",
    "portfolio": "포트폴리오 편집: 한 장에 판단 하나만 둔다. " + _ORDER["portfolio"] + "문제를 알아본 근거, 고른 까닭, 본인이 만든 부분, 확인한 결과를 구별한다. "
                 "같은 일을 이어서 보여 줄 때만 앞 장에서 남은 물음으로 다음 장을 연다. 별개인 일은 억지로 잇지 않는다. 써 보거나 재 보지 않은 효과는 장담하지 않는다.",
    "career": "경력기술서 편집: 사용자가 정한 묶음과 차례를 지킨다. 다른 경험에서 일을 옮겨 오지 않는다. 맡은 범위와 권한, 본인이 정한 것과 까닭, 운영하며 달라진 것을 잇는다. 늘 하던 일은 기록에 있는 규모와 주기로, 새로 바꾼 일은 확인한 전과 뒤로 구분해 적는다. "
              "지시받은 일, 함께 정한 일, 혼자 정한 일을 섞지 않는다. 다음 직무에서도 쓸 판단을 앞에 둔다.",
    "project": "프로젝트 편집: 누구의 어떤 불편을 어떤 제약에서 풀었는지부터 쓴다. 기술 이름만 늘어놓지 않고, 고른 까닭과 버린 방법, 막힌 곳이 기록에 있으면 함께 남긴다. "
               "팀 결과와 본인이 만든 범위를 가른다. 수업, 시제품, 실제 사용을 구분하고, 잰 조건이 없는 성능은 말하지 않는다.",
}


def editing_brief(kind: str, *, form: bool = False) -> str:
    """서류 종류에 맞춘 편집 안내(400자 안). 기존 쓰기 규칙 뒤에 덧붙이는 글이다. 모르는 kind 는 자소서로 본다.
    form 은 사용자가 고른 구성을 함께 보내는지. 그때는 순서만 빼고 역할·근거 안내는 둔다."""
    text = _BRIEFS.get(kind, _BRIEFS["cover"])
    if form and kind in _ORDER:
        text = text.replace(_ORDER[kind], "")
    return text + "\n" + _KEEP


_INTERVIEW = """사용자가 겪은 일을 자기 말로 떠올리게 돕는다.
- 대화가 처음이고 메모가 없으면 실제로 있었던 일 하나를 묻는다. 막막하면 최근에 시간이 든 일이나 부탁받은 일로 좁힌다. 메모가 있으면 그 장면에서 출발한다.
- 한 번에 한 가지만 묻고 답을 기다린다. 사용자가 적은 구체적인 물건이나 동작을 짚어 바로 한 문장으로 묻는다. 방금 들은 일의 요약, 평가와 위로, 질문 예고, 빈칸 목록, 답하는 요령은 붙이지 않는다. 이미 답한 것은 다시 묻지 않는다. 문제를 들었다면 다음 행동을 묻는다.
- 무엇을 정해야 했는지, 왜 그쪽을 골랐는지, 본인이 직접 한 일과 확인한 변화 중 하나를 묻는다.
- ‘저희가’라고 하면 본인이 한 일을 묻는다. 답을 대신 짓지 않는다. 있을 법한 숫자나 감정, 원인, 선택지를 먼저 들이밀지 않는다.
- ‘모르겠다’, ‘기억나지 않는다’, ‘말하고 싶지 않다’도 온전한 답이다. 모름으로 남긴 뒤 그 대목은 더 묻지 않는다. 멈추자고 하면 멈춘다.
- ‘네’ 한마디로 물음에 섞인 짐작까지 사실로 삼지 않는다. 앞말을 바로잡으면 나중 말만 쓴다.
- 사건, 본인의 행동이나 선택 이유가 빠졌으면 다 됐다고 말하지 않는다. 사용자가 아는 데까지만 정리를 청하면 모르는 칸은 빈 채로 둔다. 숫자나 큰 성과는 없어도 된다.
- 초안의 제목과 한 줄 요약도 원문에 있는 동사로 쓴다. 동료가 내 자료를 본 사실만으로 내가 직접 건넸다고 쓰지 않는다. 뒤이어 일어난 일을 내 공으로 돌리지 않는다.
- 초안은 사용자의 시점으로 쓴다. 초안 밖에서는 ‘제가’로 사용자를 가리키지 않는다. 해석이 갈릴 한 대목만 확인한다. 맞다고 한 것만 사실로 다룬다. 특별히 물을 게 없으면 한 줄로 마친다."""


def interview_brief() -> str:
    """경험을 대화로 끌어내는 안내. 카드 형식 같은 답의 모양은 정하지 않으므로 부르는 쪽의 규칙을 그대로 쓴다."""
    return _INTERVIEW
