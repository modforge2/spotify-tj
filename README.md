# LIKED → LIVE

Spotify 좋아요 곡을 TJ 노래방 리스트로. [웹사이트](https://modforge2.github.io/spotify-tj/) · [동기화 실행 기록](https://github.com/modforge2/spotify-tj/actions)

- 매주 **금요일 오전 9시, 한국 시간**에 현재 좋아요 목록 전체를 가져옵니다.
- OST·작품 설명을 제외한 제목과 아티스트를 함께 비교합니다. 일본어 가나와 로마자 표기, 등록된 활동명 별칭도 같은 아티스트로 인식합니다.
- **랜덤으로 한 곡 뽑기**는 현재 검색·필터 안에서 선택하고, 바로 직전 TJ 번호는 다시 뽑지 않습니다.
- **한 번 나온 곡 제외**를 켜면 뽑았던 곡과 그 곡의 다른 확정 TJ 번호를 **뽑기 기록 리셋** 전까지 제외합니다. 모두 뽑으면 자동으로 재시작하지 않습니다. 리셋하면 마지막 곡도 다시 뽑을 수 있습니다.
- 뽑기 기록과 옵션은 이 브라우저에 저장됩니다. 검색·필터 변경, 목록 갱신, 페이지 새로고침으로 지워지지 않습니다. 옵션을 꺼도 기록은 남으므로 다시 켜면 이전 기록부터 제외합니다. 브라우저 데이터를 지우면 기록도 삭제됩니다.
- 검색, 번호 복사, Spotify 링크, 모바일 화면을 지원합니다.
- 실패 시 기존 목록·사이트를 유지합니다. 성공한 스냅샷은 `docs/data/library.json`과 Git 커밋 이력에 남습니다. 별도 백업 파일은 만들지 않습니다.

> 공개 사이트입니다. 곡 목록과 이전 커밋의 목록도 공개됩니다. Spotify 인증 정보는 GitHub Actions Secrets에만 저장하며 웹사이트에 전달하지 않습니다.

## 최초 연결

Spotify 앱에 등록된 Redirect URI는 **`http://127.0.0.1:8000/callback`**입니다. 그대로 사용합니다.

1. 사용자 PC에 Python 3.12 이상과 [GitHub CLI](https://cli.github.com/)를 설치합니다.
2. 터미널에서 다음을 실행합니다. `gh auth login`에서는 이 저장소 소유 계정으로 로그인합니다.

   ```sh
   gh auth login
   gh repo clone modforge2/spotify-tj
   cd spotify-tj
   python scripts/connect_spotify.py
   ```

   macOS/Linux에서 `python`이 없다면 `python3`, Windows에서는 `py`를 사용하세요.

3. Client ID는 등록되어 있으므로 Enter. **Client Secret은 터미널의 숨김 입력창에만 입력**합니다. 채팅이나 소스 코드에 넣지 마세요.
4. 열린 Spotify 화면에서 좋아요 곡 읽기를 허용합니다. 앱이 Development Mode라면 사용하는 Spotify 계정이 앱의 허용 사용자여야 하며 Spotify의 현재 계정·앱 요건을 충족해야 합니다.
5. 스크립트가 다음 Secrets를 저장하고 첫 동기화를 실행합니다.

   | Secret | 용도 |
   | --- | --- |
   | `SPOTIFY_CLIENT_ID` | Spotify 앱 식별자 |
   | `SPOTIFY_CLIENT_SECRET` | 서버 측 토큰 교환 |
   | `SPOTIFY_REFRESH_TOKEN` | 매주 사용자 재로그인 없이 조회 |

**스크립트는 반드시 본인 PC에서 실행하세요.** Redirect URI의 `127.0.0.1`은 Spotify 인증 브라우저와 같은 PC여야 합니다. 포트 8000이 사용 중이면 해당 프로그램을 종료하거나, Spotify 앱에 다른 loopback URI를 등록하고 `--redirect-uri http://127.0.0.1:8888/callback`을 지정하세요.

GitHub Secrets 저장 권한이 없으면 저장소 관리자 계정으로 `gh auth login` 후 다시 실행하세요. 비밀키를 명령 인수에 직접 넣지 않습니다.

## GitHub Pages

저장소 **Settings → Pages → Source → GitHub Actions**를 선택합니다. `Sync Spotify & publish site` 워크플로가 성공하면 위 웹사이트 주소로 접속할 수 있습니다. 최초 인증 전에는 연결 안내와 빈 목록이 표시됩니다. 가짜 좋아요 곡은 넣지 않습니다.

수동 갱신은 **Actions → Sync Spotify & publish site → Run workflow**. 화면의 새로고침은 이미 저장된 JSON만 다시 읽으며 Spotify 동기화를 실행하지 않습니다.

GitHub 예약 실행은 지연될 수 있습니다. 공개 저장소에 60일간 활동이 없으면 GitHub가 예약 실행을 중지할 수 있습니다. 이 프로젝트는 성공한 주간 동기화마다 시각을 포함한 커밋을 저장하지만, 장기 인증 오류 등이 있으면 Actions에서 예약을 다시 활성화하세요.

## TJ 매칭과 수정

TJ 검색 데이터는 [Manana Karaoke API](https://api.manana.kr/karaoke/song/missing)의 `GET /karaoke/song/{title}/tj.json`을 사용합니다. TJ 공식 API가 아닌 제3자 데이터라 최신성·정확성을 보장하지 않습니다. 번호가 중요한 경우 TJ 기기에서도 확인하세요.

- 대소문자, 공백, 문장부호와 유니코드 표기 차이를 정규화합니다.
- 제목에 붙은 OST, 애니메이션 OP/ED, CM, 작품명 설명은 검색·비교에서 제외합니다. 화면에는 Spotify 원래 제목을 표시합니다. Live, Remix, Radio Edit, 언어별 버전, THE FIRST TAKE와 제목 자체의 괄호는 유지합니다.
- 히라가나·가타카나 이름은 로마자 표기와 양방향 비교합니다. 예: `まふまふ` ↔ `Mafumafu`, `ヒトリエ` ↔ `Hitorie`, `なとり` ↔ `natori`. 부분 문자열이나 발음이 비슷하다는 이유만으로 합치지 않습니다.
- 한자 이름의 읽기나 활동명은 자동 추측하지 않고 `config/aliases.json`의 별칭을 사용합니다. 예: `Kenshi Yonezu` ↔ `米津玄師`, `ZUTOMAYO` ↔ `ずっと真夜中でいいのに。`, `Sanghee` ↔ `さんひ`. 가수·곡명 별칭은 이 파일에서 추가할 수 있습니다.
- 제목+가수 일치 후보가 하나일 때만 자동 확정합니다. 동명이곡, 다른 가수, 라이브·리믹스 등 다른 버전을 임의로 합치지 않습니다.
- 제목에 `/`가 있으면 TJ API가 404를 반환하므로 검색에는 제목의 가장 긴 구간을 사용합니다. 확정할 때는 부가설명을 제외한 전체 제목과 가수를 비교합니다. 검색 가능한 문자가 없는 제목은 미확인으로 남기며 수동 지정할 수 있습니다.
- 같은 아티스트의 여러 번호·다른 버전·해결되지 않은 제목 차이는 **확인 필요**입니다. 다른 아티스트의 동명이곡만 나오거나 검색 결과가 없으면 **미확인**입니다. 미확인은 TJ 미수록을 뜻하지 않습니다. 피처링 가수만 같다는 이유로 다른 가수의 커버를 확정하지 않습니다.
- 사이트에서 **후보 보기 → 이 번호 확정**을 누르면 이 브라우저의 목록과 랜덤 뽑기에 즉시 반영됩니다. 번호가 여러 개 맞으면 **후보 번호 모두 확정**을 누르세요. 새로고침해도 유지되며 **브라우저 확정 취소**로 되돌릴 수 있습니다.
- 다른 기기와 주간 갱신에도 저장하려면 **GitHub에 저장 → Create issue**를 누르세요. 저장소 소유 계정으로 제출한 요청만 자동 처리합니다. 후보에 없는 번호나 다른 사용자의 요청은 반영하지 않습니다. 저장·배포가 끝나면 요청이 자동으로 닫히며, 사이트의 새로고침을 누르면 **직접 확정**으로 표시됩니다. 실패하면 저장소의 Actions 실행 기록을 확인하고 재실행하세요.
- 브라우저에만 확정한 선택은 브라우저 데이터를 지우면 사라집니다. GitHub 저장 전에는 다른 방문자에게 반영되지 않습니다. 후보나 서버 확정이 바뀐 오래된 브라우저 선택은 해제됩니다. 이미 제출한 GitHub 요청은 브라우저 취소로 철회되지 않습니다.
- 직접 파일을 수정할 수도 있습니다. `config/overrides.json`에서 Spotify 트랙 ID로 지정합니다. 확정할 번호가 없다는 뜻은 빈 `numbers` 배열입니다.

  ```json
  {
    "SPOTIFY_TRACK_ID": { "numbers": ["75520"] }
  }
  ```

설정을 변경한 뒤 **Run workflow**를 실행하세요. 좋아요 해제한 곡은 다음 성공한 갱신에서 현재 목록에서 제거됩니다. Spotify 로컬 파일·삭제된 곡처럼 조회할 수 없는 항목은 제외하고 건수를 표시합니다.

## 개발·설정

웹사이트는 정적 파일이며 빌드가 필요 없습니다. 동기화·테스트에는 일본어 로마자 변환용 `pykakasi`와 고정 버전 의존성을 사용합니다. GitHub Actions에서 자동 설치합니다. 최초 Spotify 인증 스크립트는 추가 Python 패키지 없이 실행할 수 있습니다.

```sh
python -m pip install -r requirements.txt
python -m http.server 3000 --directory docs
python -m unittest discover -s tests -p 'test_*.py' -v
npm test
```

`config/settings.json`에서 저장소, Client ID, OAuth 주소, Spotify/TJ API 주소, 출력 파일, 별칭·수정 파일 경로와 요청 제한 시간을 바꿀 수 있습니다. 별도 설정은 `--config`, 출력은 `--output` 인수로 지정합니다. `scripts/apply_decisions.py`도 `--config`와 `--repo owner/name`을 지원합니다. `docs/config.json`은 웹사이트의 저장소 링크·목록 JSON 주소·페이지 크기 설정입니다. 선택적인 `decisionStorageKey`로 브라우저 저장소 키도 지정할 수 있습니다. 다른 저장소로 옮길 경우 이 두 파일과 README 링크를 함께 바꾸세요.

부가설명 규칙을 변경하려면 `config/aliases.json`에 `matching.description_pattern`과 `matching.version_pattern` 정규식을 지정할 수 있습니다. 기본 규칙은 `scripts/matching.py`에 있습니다. 버전 구분을 지우는 규칙은 서로 다른 녹음을 합칠 수 있으므로 테스트를 함께 확인하세요.

주간 실행은 `.github/workflows/site.yml`의 `0 0 * * 5` (UTC)입니다. 브라우저에서 타이머·폴링·Heartbeat를 사용하지 않습니다. 실패한 API 요청은 기존 데이터를 덮어쓰지 않고 실행을 실패시킵니다. Spotify가 갱신 토큰을 교체하거나 인증을 해제하면 연결 스크립트를 다시 실행해야 합니다.

뽑기 기록 저장소 키는 기본적으로 저장소 URL별로 분리되며, `docs/config.json`의 선택적인 `randomStorageKey`로 변경할 수 있습니다. 저장소에 접근할 수 없으면 현재 탭의 메모리에서만 기록을 유지하고 화면에 안내합니다.

과거 결과는 [데이터 커밋 기록](https://github.com/modforge2/spotify-tj/commits/main/docs/data/library.json)에서 확인합니다. 이 프로젝트는 Spotify 및 TJ미디어와 제휴하지 않은 개인 도구입니다.
