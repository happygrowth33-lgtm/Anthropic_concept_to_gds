# Mac에서 기존 Google Cloud VM으로 배선하기

설정된 대상은 spry-byway-355422 프로젝트의 asia-northeast3-a 영역에 있는 vivado-fast-1입니다. 이 폴더는 기존 VM만 다룹니다. 새 VM을 생성하거나 결제 설정을 변경하지 않습니다.

## 방법 1. 이 채팅에 Google Cloud 연결하기

Codex 데스크톱에서 이 채팅의 환경 상세로 들어가 SSH의 Set up SSH를 선택합니다. 프로필 이름을 지정하고 Create and copy command를 누릅니다. 복사한 명령을 Mac 터미널에서 실행하고 필요하면 만든 프로필로 접속합니다. 연결된 Linux 터미널에서 다음 명령을 실행합니다.

    bash /workspace/Anthropic_concept_to_gds/tools/layout_gce/Connect-GCP.sh

Google CLI 로그인이 필요한 경우 링크를 브라우저에서 열고 확인 코드를 같은 SSH 터미널에만 붙여넣습니다. Google CLI 인증은 이 Linux 사용자 프로필에 저장됩니다. 이 명령은 VM을 조회합니다. VM을 켜지 않습니다. 사용 후에는 해당 프로필에서 gcloud auth revoke로 인증을 해제할 수 있습니다.

## 방법 2. Mac 로그인으로 직접 배선하기

이 방법에는 이 채팅의 Google 로그인이 필요하지 않습니다. 전달받은 Google-Cloud-Layout-Mac.zip을 압축 해제한 뒤 Mac 터미널에서 해당 폴더로 이동합니다. 확인만 할 때는 첫 명령만 사용합니다.

    bash Check-Access.command
    bash Run-Layout.command route both

두 번째 명령은 VM이 꺼져 있으면 켜고 과금되는 작업을 시작합니다. Mac과 네트워크 연결을 유지하고 작업이 끝날 때까지 터미널을 열어 두세요. 코어는 최대 4개를 사용합니다. 작업 시작 시 이미 실행 중이던 VM은 계속 켜 둡니다. 이 명령이 직접 시작한 VM은 정상 종료 또는 오류 시 중지하고 TERMINATED를 확인합니다. 컴퓨터 전원이 꺼지거나 프로세스가 강제 종료되면 정리 절차가 실행되지 않을 수 있습니다. 종료 후 반드시 상태를 확인하세요. 정지 상태에도 디스크 등 보관 요금은 발생할 수 있습니다.

| 명령 | 동작 |
| --- | --- |
| bash Run-Layout.command status | VM 상태만 확인 |
| bash Run-Layout.command check both | VM에서 두 입력을 열고 배치와 배선 가이드 확인. VM 과금 발생 가능 |
| bash Run-Layout.command route attn_group | 어텐션 그룹만 상세 배선 |
| bash Run-Layout.command route hbm_ctrl_ram | HBM 컨트롤러만 상세 배선 |
| bash Run-Layout.command route both | 두 블록을 순서대로 실행 |

SSH 인증은 Google CLI에 맡깁니다. 처음 접속할 때 Google CLI가 SSH 키를 등록할 수 있습니다. Mac의 키 파일이나 인증 코드를 이 채팅에 보내지 마세요.

## 파일과 작업 범위

- 해당 VM의 비공개 사용자 폴더에만 입력을 전송합니다. 패키지에는 두 설계의 전역 배선 데이터베이스, 타이밍 제약과 매크로 타이밍 모델이 들어 있으므로 공개 배포하지 마세요.
- VM에 별도 Docker 설치가 필요 없습니다. Linux x86-64, Bash, Python 3.8 이상, curl, tar, coreutils, flock, 여유 공간 2 GiB 이상과 공개 Docker Hub 접속이 필요합니다. 지정된 OpenROAD 이미지에서 약 0.95 GB를 받아 체크섬을 검증하고 필요한 파일만 로컬 폴더에 설치합니다. Vivado 설정은 건드리지 않습니다.
- 5_1_grt.odb에서 내장된 배선 가이드를 불러옵니다. 이전에 중단된 상세 배선은 저장된 체크포인트가 없어 다시 시작합니다. 원래 설정과 같이 최대 64회 반복합니다. VM 내부 실행 제한은 두 작업 합계 4시간이며 부팅, 전송, 결과 수집 시간은 별도입니다. 제한을 초과하면 해당 블록의 ODB가 완성되지 않을 수 있습니다.
- 완료된 결과는 Mac의 asap7-날짜-번호 폴더 안 output.tar.gz와 session.log입니다. 로그와 메트릭, 생성된 5_2_route.odb 및 SDC를 포함합니다. VM에도 작업 폴더가 남습니다. 실제 상세 배선 결과의 연결성과 위반 수를 확인한 뒤 마무리 배선, GDS, 추출, 3개 코너 타이밍, 전원과 동등성 검사가 필요합니다.
- 이 패키지의 로컬 검증은 두 블록의 설계 데이터, 배치와 가이드 확인, 런타임 구성 및 모의 VM 상태 전환까지입니다. Google 로그인, 실제 VM 구동과 원격 배선은 별도입니다.

## Mac에서 이 작업 환경으로 결과까지 돌려보내기

Mac에서 해당 Codex 작업 환경용 SSH 프로필과 Google CLI 로그인이 모두 동작할 때 쓸 수 있습니다. 같은 레이아웃 작업이 VM에 이미 실행 중이면 중복 실행하지 마세요. Mac 터미널에서 아래의 PROFILE을 연결해 둔 SSH 프로필 이름으로 바꿉니다.

    scp PROFILE:/workspace/output/Relay-from-Mac.command ~/Downloads/Relay-from-Mac.command
    bash ~/Downloads/Relay-from-Mac.command PROFILE

이 명령은 현재 작업 환경에서 배선 패키지를 가져와 SHA-256을 대조하고, 기존 VM에서 두 블록의 배선을 순서대로 실행합니다. Mac의 임시 작업 폴더와 이 작업 환경에 결과를 저장하고 체크섬을 확인합니다. 위의 실행 비용과 전원 관리 정책이 그대로 적용됩니다. 네트워크와 터미널을 유지하세요. 작업 전에 이미 켜져 있던 VM의 종료는 소유자가 관리합니다.
