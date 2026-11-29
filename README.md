# kojalit — 한일 직역 번역기

한국어 ⇄ 일본어를 **형태소 단위로 1:1 대응**시켜 옮기는 직역 엔진입니다. 자연스러운 의역 대신 원문의 구조가 그대로 보이는 번역을 만듭니다.

```
저는 학교에서 공부했습니다.   →  私は学校で工夫しました。      (직역: 같은 한자어원)
                                   私は学校で勉強しました。      (의미 우선 모드)
너무 비싸네요.                →  高すぎますね。
私は日本語を勉強しています。  →  나는 일본어를 공부하고 있습니다.
食べすぎた。                  →  너무 먹었다.
```

## 기능

- **같은 한자어원으로 바꾸기**: 한자어는 같은 한자를 쓰는 상대 언어의 말로 옮깁니다(공부 → 工夫, 勉強 → 면강). 뜻이 맞는 단어(勉強, 공부)는 다음 후보로 함께 나옵니다.
- **문법 1:1 대응**: 조사, 선어말·종결·연결·전성 어미, 보조 용언, 조동사를 1:1로 대응시킵니다. 예를 들어 `-습니다 → 〜ます/です`, `-고 있다 → 〜ている`, `-ㄹ 수 있다 → 〜ことができる`.
- **한쪽에만 있는 문법 대응**: `〜すぎる ↔ 너무 〜`, `〜やすい ↔ -기 쉽다`, `〜にくい ↔ -기 어렵다`, `〜始める ↔ -기 시작하다`, `〜続ける ↔ 계속 〜`.
- **동음이의어 후보 출력**: 사기 → 詐欺 / 士気 / 死期 …, 말 → 言葉 / 馬, 배 → 腹 / 船 / 梨 처럼 한 형태에 해당하는 말을 모두 후보로 냅니다.
- **양방향 번역**: 한 → 일, 일 → 한 모두 지원하고, 입력 문자로 방향을 자동 판별합니다.
- **로컬 웹 UI**: 후보가 여러 개인 구를 누르면 후보(출처·읽기·뜻·메모)를 보고 골라 문장에 반영할 수 있습니다.
- **규칙 문서**: [`docs/RULES.md`](docs/RULES.md)에 직역 규칙 전체를 정리했습니다. 코드의 대응표에서 자동 생성되므로 실제 동작과 항상 같습니다.

## 설치

Python 3.10 이상이 필요합니다.

```bash
git clone https://github.com/zustuser/ko-ja-literal-translator.git
cd ko-ja-literal-translator
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"            # AI 사전 확장 도구까지 쓰려면 ".[dev,ai]"
python scripts/build_data.py       # JMdict·Unihan 을 받아 색인 생성 (한 번만, 약 1분)
```

`build_data.py`가 하는 일:
- `data/raw/`에 받는 것: [jmdict-simplified](https://github.com/scriptin/jmdict-simplified) 최신 릴리스(약 11MB), Unicode `Unihan.zip`(약 8MB)
- 만드는 것: `data/jmdict.sqlite`(약 64MB). JMdict 항목, 표기 색인, 한글음 → 한자어 역색인이 들어 있습니다.
- 한국어기초사전(국립국어원) 전체 JSON(약 84MB, 로그인 불필요)도 받아 `data/krdict.sqlite`를 만듭니다.
  표제어 48,827개의 **원어 한자**(30,072개)와 뜻별 **일본어 대역어**(JMdict로 확인된 79,842개)가 들어 있습니다.
  건너뛰려면 `--no-krdict`, 따로 만들려면 `python scripts/build_krdict.py`를 씁니다.
- 다시 만들려면 `--force`를 붙입니다.

## 사용법

### 웹

```bash
python -m kojalit.web --open        # http://127.0.0.1:8765
```

- 상단에서 방향(자동 / 한→일 / 일→한)과 모드(직역 / 의미 우선)를 고릅니다.
- 점선 밑줄 구간은 후보가 여러 개인 곳입니다. 눌러서 고르면 문장에 바로 반영되고, `복사`는 현재 선택된 문장을 복사합니다.
- 아래 표에서 원문 구 → 선택된 번역 → 다른 후보를 한눈에 볼 수 있습니다.

### 명령줄

```bash
kojalit "사기를 당했어요."
#  詐欺を遭いました。
#   · 사기 → 詐欺(같은 한자어) / 士気(같은 한자어) / 死期 … 
#   · 당했어요 → 遭いました(피해를 입다) / されました(당하다(수동))

kojalit --dir ja2ko --mode meaning "私は日本語を勉強しています。"
kojalit --json "말이 빨리 달린다."
```

### Python

```python
from kojalit import Translator

tr = Translator()
r = tr.translate("내일 친구와 같이 영화를 봅시다.")      # direction="auto", mode="literal"
print(r.text)                       # 来日友達と一緒に映画を見ましょう。
for p in r.phrases:
    if p.ambiguous:
        print(p.src, [c.text for c in p.cands])   # 내일 ['来日', '明日']
r.to_dict()                         # 웹 API 와 같은 JSON 구조
```

### HTTP API

`POST /api/translate`에 `{"text": "...", "direction": "auto|ko2ja|ja2ko", "mode": "literal|meaning", "max_cands": 5}`를 보내면 `{text, phrases: [{src, cands: [{text, source, reading, gloss, note, hanja}], ambiguous}], notes}`를 돌려줍니다.

## 동작 방식

```
한국어 ─ Kiwi 형태소 분석 ─┐                       ┌─ jconj 일본어 활용 ─ 일본어
                          ├─ 어휘: AI 사전 + JMdict ┤
일본어 ─ MeCab/UniDic ────┘   문법: grammar.py 표   └─ Kiwi.join 한국어 생성 ─ 한국어
```

| 구성 요소 | 역할 |
|---|---|
| `kojalit/ko2ja.py` | 한→일 엔진. 체언 후보를 만들고, 용언 어간에 어미·보조 용언을 모아 일본어 활용형으로 만듭니다. |
| `kojalit/ja2ko.py` | 일→한 엔진. 문절 단위로 묶고 조사·조동사·보조 동사를 한국어 어미로 바꾼 뒤 Kiwi로 생성합니다. |
| `kojalit/grammar.py` | 문법 대응표 전부 (조사, 어미, 보조 용언, 〜すぎる류 구문, 부호) |
| `kojalit/jconj.py` | 일본어 활용 엔진 (오단·일단·する·来る·い형용사·な형용사·명사+だ) |
| `kojalit/hanja.py` | 한자 → 한국 한자음, 두음법칙, 구자체 ↔ 신자체 |
| `kojalit/jmdict.py` | JMdict SQLite 조회 (한글음 → 같은 한자어) |
| `kojalit/aidict.py` | AI 비공식 한일 사전 로더 |

후보 순위와 규칙 전체는 [`docs/RULES.md`](docs/RULES.md)를 보세요.

## AI 비공식 한국어–일본어 사전 (JMdict 기반)

`data/ai_dict/*.tsv`는 **AI(Claude)가 만든 비공식** 한일 대응 사전입니다. 일본어 표제어는 모두 JMdict 표제어이고, `jmdict_id` 열로 JMdict 항목에 연결됩니다.

| 열 | 내용 |
|---|---|
| `ko` / `ko_pos` | 한국어 표제어(용언은 `-다`)와 Kiwi 품사 |
| `ja` / `ja_pos` | 일본어 표제어(JMdict 표기)와 JMdict 품사 코드 |
| `hanja` | 한국어 한자어의 한자 표기 (예: 공부 → 工夫). 동음 한자어의 순위를 정하는 데 씁니다. |
| `note` | 뜻 구분 메모. 동음이의어 후보 옆에 표시됩니다. |
| `jmdict_id` | 연결된 JMdict 항목 ID (`validate`가 채웁니다) |

파일 구성:
- `core.tsv`: 고유어, 대명사, 의존명사, 부사, 동사·형용사, 한자가 같지만 뜻이 다른 말
- `sino.tsv`: 자주 쓰는 한자어와 외래어
- `basic.tsv`: 일상 기본어 보충 (신체·음식·동사·형용사·부사)
- `youtube.tsv`: 구어·시사 어휘 (슈카월드·ReHacQ 최근 영상 60편 스크립트의 빈도 상위 빈틈에서 작성)
- `generated.tsv`: 아래 `generate` 명령이 추가하는 파일

```bash
python scripts/build_ai_dict.py validate                         # JMdict 대조 + jmdict_id 채우기
python scripts/build_ai_dict.py generate --text corpus.txt       # 말뭉치에서 사전에 없는 말을 골라 Claude 로 생성
python scripts/build_ai_dict.py generate --words words.txt --limit 100
```

`generate`는 Claude API(`claude-opus-5-5`, 구조화 출력)를 씁니다. 결과는 JMdict에 실제로 있는 표제어만 받아들입니다. 사용하려면 `ANTHROPIC_API_KEY`나 `ant auth login` 자격 증명이 필요하고, 호출 비용이 듭니다. 생성된 항목은 사람이 검토한 뒤 `core.tsv`/`sino.tsv`로 옮기는 것을 권장합니다.

## 기본 단어 보충하기

번역 결과에 `〔고프〕する`처럼 `〔 〕`가 남거나, 가나 음역·엉뚱한 한자음(お腹 → 오나카, 窓 → 창)이 나오면 그 단어가 사전에 없다는 뜻입니다. 보충 순서는 이렇습니다.

**1. 빠진 단어 찾기** (API 불필요)

```bash
python scripts/build_ai_dict.py missing "배가 고프네." "喉が渇いた。"
python scripts/build_ai_dict.py missing --text 내문장들.txt          # 한·일 섞여 있어도 됨
python scripts/build_ai_dict.py missing --text 내문장들.txt --append # user.tsv 에 빈 양식으로 추가
```

한자어처럼 한자음으로 처리되는 말은 빼고, 실제로 빈 단어만 빈도순으로 보여 줍니다.

**2. `data/ai_dict/user.tsv`(또는 아무 이름의 `.tsv`)에 한 줄씩 채우기** (탭으로 구분)

```
ko	ko_pos	ja	ja_pos	hanja	note	jmdict_id
고프다	VA	空く	v5k		배가 고프다	
목	NNG	首	n		신체	
목	NNG	喉	n		목구멍	
차리다	VV	用意	vs		밥을 차리다	
창문	NNG	窓	n	窓門	창문	
```

- 용언은 `-다` 기본형으로 씁니다. `ko_pos`는 Kiwi 품사입니다(NNG 명사, VV 동사, VA 형용사, MAG 부사, NP 대명사, NNB 의존명사).
- `ja_pos`는 JMdict 품사입니다(n, v1, v5k/v5r/v5u…, adj-i, adj-na, adv, `vs`=명사+する).
- 뜻이 여럿이면 줄을 여러 개 씁니다. 그러면 동음이의어 후보로 나오고, `note`가 후보 옆에 표시됩니다.
- 한자어는 `hanja`에 한국식 한자를 적으면, 같은 음의 한자어 가운데 그 한자가 먼저 나옵니다.
- 한 줄이 양방향에 모두 쓰입니다(목 → 首/喉, 喉 → 목).
- 일본어 칸이 빈 줄은 무시되므로 `--append`로 만든 양식을 천천히 채워도 됩니다.
- 파일을 저장하면 실행 중인 웹 서버에도 바로 반영됩니다(재시작 불필요).

**3. 검증**

```bash
python scripts/build_ai_dict.py validate   # 일본어가 JMdict 표제어인지 확인하고 jmdict_id 채우기
python -m pytest                           # 회귀 테스트
```

**많이 넣고 싶을 때 (Claude API)**

```bash
python scripts/build_ai_dict.py generate --text 내문장들.txt --limit 200
```

사전에 없는 한국어 단어를 골라 Claude에게 일본어 대응어를 묻고, JMdict에 있는 표제어만 `generated.tsv`에 넣습니다. API 키가 필요하고 호출 비용이 듭니다. 결과는 한 번 훑어보는 것을 권장합니다.

## 규칙 바꾸기

1. `kojalit/grammar.py`의 표를 고칩니다. 예를 들어 `JA_STEM_AUX`에 `"合う": "together"`를 추가하고, 대응하는 한국어를 `KO_OP_PREFIX`나 `KO_OP_MORPHS`에 넣습니다.
2. 일본어 형태가 새로 필요하면 `kojalit/jconj.py`의 `derive()`에 추가합니다.
3. `python scripts/gen_rules.py`로 `docs/RULES.md`를 다시 생성하고, `python -m pytest`로 회귀 테스트를 돌립니다.

## 기획

앞으로의 개선 항목은 [`docs/기획서.md`](docs/기획서.md)에 정리되어 있습니다.

## 한계

- 직역이 목적이라 조사의 격 지배는 바꾸지 않습니다(`를 만나다 → を会う`).
- 높임 `-시-`는 형태를 생략하고 메모로만 표시합니다.
- 문맥으로 뜻을 고르지 않습니다. 동음이의어는 후보로 내고, 고르는 것은 사용자가 합니다.
- 한자어 순위는 JMdict 상용 여부와 AI 사전 기록에 따릅니다. 사전에 없는 한자어는 순위가 부정확할 수 있습니다.

## 라이선스와 출처

| 구성 요소 | 라이선스 | 설명 |
|---|---|---|
| 이 저장소의 코드 | MIT | `LICENSE` |
| `data/ai_dict/*.tsv` | CC BY-SA 4.0 | AI가 생성한 비공식 데이터. JMdict 항목에 연결된 파생 데이터이므로 JMdict과 같은 조건 |
| [JMdict](https://www.edrdg.org/jmdict/j_jmdict.html) (EDRDG) | CC BY-SA 4.0 | 일본어 사전. 저장소에 포함하지 않고 `build_data.py`가 내려받음 |
| [jmdict-simplified](https://github.com/scriptin/jmdict-simplified) | CC BY-SA 4.0 (데이터) | JMdict의 JSON 변환본 |
| [한국어기초사전](https://krdict.korean.go.kr) (국립국어원) | CC BY-SA 2.0 KR | 원어 한자·일본어 대역어. 저장소에 포함하지 않고 `build_krdict.py`가 내려받음. 번역 후보에 `기초사전`으로 표시 |
| [Unicode Unihan](https://www.unicode.org/charts/unihan.html) | Unicode License v3 | 한자 → 한국 한자음(`kHangul`), 신자체/구자체 변이 |
| [Kiwi (kiwipiepy)](https://github.com/bab2min/kiwipiepy) | LGPL-3.0 | 한국어 형태소 분석과 생성(`join`) |
| [fugashi](https://github.com/polm/fugashi) | MIT | MeCab 파이썬 래퍼 |
| [unidic-lite](https://github.com/polm/unidic-lite) | BSD-3-Clause (UniDic 2.1.2) | 일본어 형태소 사전 |
| [FastAPI](https://fastapi.tiangolo.com/) / [Uvicorn](https://www.uvicorn.org/) | MIT / BSD-3-Clause | 로컬 웹 서버 |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) | MIT | AI 사전 확장 도구(선택) |

This package uses the [JMdict](https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project) dictionary files. These files are the property of the [Electronic Dictionary Research and Development Group](https://www.edrdg.org/), and are used in conformance with the Group's [licence](https://www.edrdg.org/edrdg/licence.html).
