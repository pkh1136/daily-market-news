# CLAUDE.md

## 배포 규칙

- 사용자가 사이트 수정(코드, 템플릿, 스타일, 데이터, 빌드 스크립트 등)을 요청하면, 작업이 끝난 뒤 자동으로 GitHub `main`까지 푸시해서 Pages 배포가 실행되게 한다. 별도 확인을 묻지 않는다.
- 순서:
  1. 작업 브랜치(`main-sdr77l`)에서 변경을 커밋한다.
  2. `git fetch origin main`으로 원격 `main`을 받고, 필요하면 `git merge --no-edit origin/main`으로 병합한다. 강제 푸시(force push)는 하지 않는다.
  3. 검증을 통과시킨다: `python3 -m unittest discover -s tests`, `python3 build.py`, `python3 tools/validate.py`. error가 하나라도 있으면 푸시하지 않고 사용자에게 알린다.
  4. `git push origin main-sdr77l:main`으로 `main`에 푸시하고, `git push origin main-sdr77l`로 작업 브랜치에도 같은 커밋을 반영한다.
- 배포 결과는 GitHub Actions(`.github/workflows/pages.yml`)가 처리한다. 푸시 후 완료 여부를 사용자에게 알린다.
- 이 규칙은 사용자가 수정을 요청한 경우에만 적용된다. 질문이나 조사 요청에는 푸시하지 않는다.

## 저장소 메모

- 섹션 레이아웃은 `static/style.css`(`.sec-body`, `.st-feature`, `.sec-list`)에서 정의하며, 모든 호에 공통으로 적용된다.
- `data/*.json`은 GitHub Actions가 `main`에 다시 커밋할 수 있으므로, 푸시 전에 항상 `git fetch`와 병합을 먼저 한다.
