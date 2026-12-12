{
  pkgs,
  source,
  overlay,
}:
let
  # Distinct derivations make it visible if a tie accidentally selects our build.
  select =
    version:
    let
      channel = pkgs.runCommand "codex-channel-fixture-${version}" { inherit version; } "touch $out";
      selected =
        (pkgs.appendOverlays [
          (_: _: { codex = channel; })
          overlay
        ]).codex;
    in
    {
      inherit channel selected;
    };
  older = select "0.0.0";
  equal = select source.version;
  newer = select "${source.version}.1";
in
assert older.selected.drvPath == source.drvPath;
assert equal.selected.drvPath == equal.channel.drvPath;
assert newer.selected.drvPath == newer.channel.drvPath;
pkgs.runCommand "codex-overlay-selection" { } "touch $out"
