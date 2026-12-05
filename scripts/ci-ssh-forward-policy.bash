#!/usr/bin/env bash
set -euo pipefail
fixture="$(mktemp -d /tmp/umeko-forward-policy.XXXXXX)"
chmod 755 "$fixture"
ssh-keygen -q -t ed25519 -N '' -f "$fixture/host-key"
ssh-keygen -q -t ed25519 -N '' -f "$fixture/test-client"
cp "$fixture/test-client.pub" "$fixture/authorized"
sed 's/^/no-port-forwarding /' "$fixture/test-client.pub" > "$fixture/authorized-restricted"
sudo mkdir -p /run/sshd
sshd_pid=''
ssh_pid=''
cleanup() {
  if [ -n "$ssh_pid" ]; then kill "$ssh_pid" 2>/dev/null || true; fi
  if [ -n "$sshd_pid" ]; then sudo kill "$sshd_pid" 2>/dev/null || true; fi
}
trap cleanup EXIT
for case in allow-local deny allow-remote key-restriction; do
  setting=no
  key=authorized
  case "$case" in
    allow-local) setting=local ;;
    allow-remote) setting=remote ;;
    key-restriction) setting=yes; key=authorized-restricted ;;
  esac
  cat > "$fixture/$case.conf" <<EOF
Port 30681
ListenAddress 127.0.0.1
HostKey $fixture/host-key
PidFile $fixture/$case.pid
AuthorizedKeysFile $fixture/$key
StrictModes no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
UsePAM yes
AllowUsers $USER
AllowTcpForwarding $setting
EOF
  printf '[127.0.0.1]:30681 %s\n' "$(cut -d ' ' -f 1,2 "$fixture/host-key.pub")" > "$fixture/known-hosts"
  sudo /usr/sbin/sshd -f "$fixture/$case.conf"
  sshd_pid="$(cat "$fixture/$case.pid")"
  opts=(-o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o "UserKnownHostsFile=$fixture/known-hosts"
    -o ExitOnForwardFailure=yes -p 30681 -i "$fixture/test-client" "$USER@127.0.0.1")
  ssh -v -N -n -L 127.0.0.1:30682:127.0.0.1:30683 "${opts[@]}" 2>"$fixture/$case.log" &
  ssh_pid=$!
  timeout 10 bash -c 'until grep -q "Local forwarding listening on 127.0.0.1" "$1"; do sleep .1; done' _ "$fixture/$case.log"
  kill -0 "$ssh_pid"
  echo "$case, before first connection: authenticated and local bind succeeded"
  bash -c 'printf probe >/dev/tcp/127.0.0.1/30682'
  if [ "$case" = allow-local ]; then
    expected='connect failed: Connection refused'
  else
    expected='administratively prohibited'
  fi
  timeout 10 bash -c 'until grep -q "$1" "$2"; do sleep .1; done' _ "$expected" "$fixture/$case.log"
  grep -E 'Authenticated to|Local forwarding listening|Connection to port|new direct-tcpip|open failed' "$fixture/$case.log"
  kill "$ssh_pid"; wait "$ssh_pid" 2>/dev/null || true; ssh_pid=''
  if [ "$case" = allow-local ]; then
    if ssh -v -N -n -R 127.0.0.1:0:127.0.0.1:30683 "${opts[@]}" 2>"$fixture/reverse.log"; then
      echo 'Unexpected reverse forwarding success' >&2; exit 1
    fi
    grep -E 'remote port forwarding failed|remote forward failure' "$fixture/reverse.log"
  fi
  sudo kill "$sshd_pid"; sshd_pid=''
done
