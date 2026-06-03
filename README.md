# MediaPipe Hands 터치리스 맥도날드 키오스크

웹캠으로 손을 인식해 멀리서도 맥도날드 스타일 키오스크를 조작하는 영상처리 응용프로그램입니다.  
검지 끝을 화면 포인터로 사용하고, 손가락을 카메라 쪽으로 "누르는 동작"을 하면 메뉴 버튼이 선택되어 장바구니에 추가됩니다.

## 프로젝트 개요

- 웹캠 실시간 입력
- MediaPipe Hands 기반 손 랜드마크 21개 검출
- 검지 끝 landmark 8을 원형 포인터로 표시
- 버튼 위에 포인터가 올라가면 hover 표시
- 손을 앞으로 미는 press 동작으로 버튼 클릭
- 카테고리, 메뉴 카드, 장바구니, 수량 조절, 삭제, 주문 완료 UI 제공
- 손이 사라지면 입력 상태 초기화
- FPS와 현재 인식 상태 표시

## 파일 구조

```text
main.py
hand_detector.py
gesture_recognizer.py
kiosk_ui.py
kiosk_controller.py
utils.py
requirements.txt
README.md
```

## MediaPipe Hands 활용 방식

`hand_detector.py`는 MediaPipe Tasks의 `HandLandmarker`를 사용해 한 손의 21개 랜드마크를 검출합니다.  
각 랜드마크는 `(x, y, z)` 정규화 좌표로 저장됩니다.

주요 랜드마크:

- `0`: 손목
- `4`: 엄지 끝
- `8`: 검지 끝, 키오스크 포인터
- `5`: 검지 MCP, 손바닥 폭 계산 기준점
- `17`: 새끼 MCP, 손바닥 폭 계산 기준점

카메라 영상은 사용자가 거울처럼 느끼도록 좌우 반전해서 보여주며, 오른손/왼손 라벨도 반전 화면 기준에 맞게 보정합니다.

## Press 인식 원리

엄지와 검지를 붙이는 pinch 클릭은 제거했습니다.  
대신 사용자가 멀리서 버튼을 가리킨 뒤 손가락을 앞으로 누르는 듯한 움직임을 press로 판단합니다.

`gesture_recognizer.py`의 press 판단 값:

- 포인터 위치: `index_tip = landmark 8`
- 손바닥 폭: `palm_width = distance(landmark 5, landmark 17)`
- 손 크기 변화량: 이전 프레임 대비 `palm_width` 증가량
- 깊이 변화량: 이전 프레임 대비 `index_tip.z` 변화량
- 손 전체 이동량: 손 중심 좌표 변화량

상태 머신:

- `NO_HAND`: 손 없음, 입력 중지
- `HOVER`: 포인터가 버튼 위에 있음
- `PRESSING`: 누르는 동작 후보가 감지됨
- `PRESSED`: 클릭 1회 발생
- `RELEASED`: 손이 뒤로 빠지거나 안정화되어 다음 클릭 준비

오작동 방지:

- 포인터 좌표 smoothing
- press cooldown
- 같은 버튼을 누르고 있는 동안 반복 클릭 금지
- 손 전체가 빠르게 흔들리면 press 무시
- 손이 사라지면 상태 초기화

## 키오스크 사용 방법

1. 프로그램을 실행합니다.
2. 카메라 앞에 손을 올립니다.
3. 검지 끝 원형 포인터로 버튼을 가리킵니다.
4. 손가락을 화면 쪽으로 살짝 누르듯이 카메라 방향으로 밀면 선택됩니다.
5. 메뉴 카드를 누르면 장바구니에 추가됩니다.
6. 장바구니의 `+`, `-`, `Del` 버튼으로 수량을 조절하거나 삭제합니다.
7. `ORDER` 버튼을 누르면 주문 완료 화면이 표시됩니다.
8. `NEW ORDER`를 누르면 새 주문을 시작합니다.

종료:

- `q` 또는 `ESC`

## 실행 방법

```cmd
git clone https://github.com/kdh1226/touchless-kiosk.git
cd touchless-kiosk
pip install -r requirements.txt
python main.py
```

이미 프로젝트 폴더를 받아둔 경우에는 해당 폴더에서 아래 명령만 실행하면 됩니다.

```cmd
pip install -r requirements.txt
python main.py
```

## 테스트

```cmd
python -m unittest discover -s tests -v
```

테스트 항목:

- 포인터가 버튼 위에 있을 때 hover 인식
- press 동작에서 버튼 클릭 발생
- press 유지 중 반복 클릭 방지
- release 후 다시 press 가능
- 손이 없으면 입력 중지
- 장바구니 추가, 수량 변경, 삭제, 주문 완료

## 한계점

- 일반 웹캠의 z 좌표는 깊이 센서가 아니기 때문에 조명, 거리, 손 각도에 따라 흔들릴 수 있습니다.
- OpenCV 기본 글꼴은 한글 렌더링이 제한적이라 UI 텍스트는 영어 중심으로 표시했습니다.
- 실제 결제, 영수증 출력, 매장 주문 시스템 연동은 포함하지 않았습니다.
- 메뉴 이미지는 실제 상품 사진 대신 간단한 색상 카드와 도형으로 표현했습니다.

## 개선 방향

- 사용자별 press 민감도 자동 보정
- dwell click과 press click을 함께 쓰는 접근성 모드
- 실제 메뉴 이미지와 영양 정보 표시
- 음성 안내 또는 효과음 추가
- 주문 내역 저장, 결제 화면, 영수증 출력 기능
- 깊이 카메라를 이용한 더 안정적인 누르기 감지
