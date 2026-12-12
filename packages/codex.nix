{
  codex,
  fetchFromGitHub,
  fetchurl,
  lib,
  python3,
  runCommand,
  source ? builtins.fromJSON (builtins.readFile ./codex-source.json),
}:
let
  v8Release = "https://github.com/openai/codex/releases/download/rusty-v8-v${source.v8.version}";
  base = codex.override {
    librusty_v8 = fetchurl {
      name = "librusty_v8-${source.v8.version}";
      url = "${v8Release}/librusty_v8_ptrcomp_sandbox_release_aarch64-apple-darwin.a.gz";
      sha256 = source.v8.archiveHash;
    };
    librusty_v8_src_binding = fetchurl {
      name = "src_binding-${source.v8.version}";
      url = "${v8Release}/src_binding_ptrcomp_sandbox_release_aarch64-apple-darwin.rs";
      sha256 = source.v8.bindingHash;
    };
  };
in
base.overrideAttrs (
  final: previous: {
    inherit (source) version cargoHash;
    buildCommit = source.rev;
    src = fetchFromGitHub {
      owner = "openai";
      repo = "codex";
      rev = source.rev;
      hash = source.srcHash;
    };
    passthru = previous.passthru // {
      tests = previous.passthru.tests // {
        stable-runtime = runCommand "codex-${source.version}-stable-runtime" { } ''
          test -e ${final.finalPackage.tests.voice-runtime}
          test "$(${lib.getExe final.finalPackage} --version)" = ${lib.escapeShellArg "codex-cli ${source.version}"}
          ${python3}/bin/python3 -I ${../tests/check_codex_app_server.py} ${lib.getExe final.finalPackage}
          touch "$out"
        '';
      };
    };
  }
)
