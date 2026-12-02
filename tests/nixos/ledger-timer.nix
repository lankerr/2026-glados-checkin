{ pkgs, project }:
pkgs.testers.runNixOSTest {
  name = "glados-ledger-timer";
  nodes.machine = { lib, ... }: {
    imports = [ project.nixosModules.default ];
    time.timeZone = "Asia/Shanghai";
    services.timesyncd.enable = false;
    networking.hosts."127.0.0.1" = [ "glados.cloud" "glados.rocks" "glados.network" "glados.space" "glados.one" ];
    services.glados-checkin = {
      enable = true;
      mode = "ledger";
      environmentFile = "/run/glados-fixture/env";
      checkinTime = "18:45:00";
    };
    # Keep the daily calendar expression; shorten only the jitter/coalescing.
    systemd.timers.glados-checkin.timerConfig = {
      RandomizedDelaySec = lib.mkForce "0";
      AccuracySec = "1s";
    };
    systemd.services.ledger-fixture = {
      serviceConfig.ExecStart = "${pkgs.python3}/bin/python ${./ledger-fixture.py}";
      path = [ pkgs.openssl ];
      preStart = ''
        mkdir -p /run/glados-fixture
        cd /run/glados-fixture
        openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=glados.cloud \
          -addext subjectAltName=DNS:glados.cloud -keyout key.pem -out cert.pem
        chmod 644 cert.pem
      '';
    };
  };
  testScript = ''
    start_all()
    unit = "glados-checkin.service"
    timer = "glados-checkin.timer"
    base = "/run/glados-fixture"
    machine.wait_for_unit("multi-user.target")
    machine.succeed(f"systemctl stop {timer}")
    machine.succeed("timedatectl set-time '2030-04-01 18:43:00'")
    assert machine.succeed("timedatectl show -p Timezone --value").strip() == "Asia/Shanghai"
    machine.succeed("systemctl start ledger-fixture")
    machine.wait_for_open_port(443)
    machine.fail(f"systemctl start {unit}")  # required runtime file is still absent
    machine.succeed(f"test ! -e {base}/reads")
    machine.succeed(f"umask 077; printf '%s\\n' 'GLADOS_COOKIE=gld:sess=fixture; gld:sess.sig=demo' 'REQUESTS_CA_BUNDLE={base}/cert.pem' > {base}/env")
    machine.succeed(f"systemctl start {unit}")
    receipt = f"journalctl -b -u {unit} -o cat | grep -Fc '已确认签到入账 1/1'"
    assert machine.succeed(f"wc -l < {base}/reads").strip() == "1"
    assert machine.succeed(receipt).strip() == "1"
    machine.succeed(f"systemctl clean --what=state {timer}; systemctl start {timer}")
    machine.succeed(f"systemctl list-timers --all {timer} | grep '18:45:00'")
    machine.succeed("timedatectl set-time '2030-04-01 18:44:55'")
    machine.wait_until_succeeds(f"test $(wc -l < {base}/reads) -eq 2 && test $({receipt}) -eq 2", timeout=45)
    assert machine.succeed(f"systemctl show {unit} -p Result --value").strip() == "success"
    assert machine.succeed(f"systemctl show {unit} -p ExecMainStatus --value").strip() == "0"
    print("PASS: NixOS VM, Asia/Shanghai daily 18:45; missing env rejected, manual + timer = two authenticated fixture GETs, two journal receipts, exit 0")
  '';
}
