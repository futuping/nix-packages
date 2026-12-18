{
  description = "Additional Nix packages and overlays";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

    # Keep the recipe, compiler and runtime used for source releases identical
    # in CI and in configurations that override this flake's main nixpkgs input.
    codex-build-nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";

    neomacs = {
      # Keep this version even when the other inputs are updated.
      url = "github:eval-exec/neomacs/ac55a92a45fb2c93a98b27d72fffb02b057f9fe5";
      # Reuse upstream's locked build dependencies as well as its package.
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      codex-build-nixpkgs,
      neomacs,
    }:
    let
      maintainerSystems = [
        "aarch64-darwin"
        "x86_64-linux"
      ];
      forMaintainerSystems = nixpkgs.lib.genAttrs maintainerSystems;

      aarch64DarwinPkgs = import nixpkgs {
        system = "aarch64-darwin";
        config.allowUnfree = true;
      };
      egoLitePackageCheck = aarch64DarwinPkgs.writeShellScript "ego-lite-package-check" ''
        set -euo pipefail
        export LC_ALL=C

        application="${self.packages.aarch64-darwin.ego-lite}/Applications/ego lite.app"
        signature_details="$(/usr/bin/codesign -d --verbose=4 "$application" 2>&1)"
        printf '%s\n' "$signature_details" | ${aarch64DarwinPkgs.gnugrep}/bin/grep -Fqx \
          'Authority=Developer ID Application: CITRO LABS PTE. LIMITED (JGQLC6YQYJ)'
        printf '%s\n' "$signature_details" | ${aarch64DarwinPkgs.gnugrep}/bin/grep -Fqx \
          'TeamIdentifier=JGQLC6YQYJ'
        /usr/bin/codesign --verify --deep --strict "$application"
        gatekeeper="$(/usr/sbin/spctl --assess --type execute --verbose=4 "$application" 2>&1)"
        printf '%s\n' "$gatekeeper" | ${aarch64DarwinPkgs.gnugrep}/bin/grep -Fqx \
          'source=Notarized Developer ID'
        test -x "${self.packages.aarch64-darwin.ego-lite}/bin/ego-browser"
      '';
      shardxLauncherPackageCheck = aarch64DarwinPkgs.writeShellScript "shardx-launcher-package-check" ''
        set -euo pipefail
        export PYTHONDONTWRITEBYTECODE=1
        export PYTHONNOUSERSITE=1
        cd ${self}
        exec ${aarch64DarwinPkgs.python314}/bin/python3 -m tests.check_shardx_launcher \
          "${self.packages.aarch64-darwin.shardx-launcher}" \
          "${self.packages.aarch64-darwin.shardx-launcher.version}"
      '';
      wordcraftCliPackageCheck = aarch64DarwinPkgs.writeShellScript "wordcraft-cli-package-check" ''
        set -euo pipefail
        export LC_ALL=C
        export PYTHONDONTWRITEBYTECODE=1
        export PYTHONNOUSERSITE=1

        executable="${self.packages.aarch64-darwin.wordcraft-cli}/bin/wordcraft-cli"
        /usr/bin/codesign --verify --strict --all-architectures "$executable"
        signature_details="$(/usr/bin/codesign -d --verbose=4 "$executable" 2>&1)"
        printf '%s\n' "$signature_details" | ${aarch64DarwinPkgs.gnugrep}/bin/grep -Fqx \
          'Authority=Developer ID Application: Learning Machines LLC (DJ6XS33FX8)'
        printf '%s\n' "$signature_details" | ${aarch64DarwinPkgs.gnugrep}/bin/grep -Fqx \
          'TeamIdentifier=DJ6XS33FX8'
        architectures="$(/usr/bin/lipo -archs "$executable")"
        [[ " $architectures " == *" arm64 "* ]]
        [[ " $architectures " == *" x86_64 "* ]]
        "$executable" --version
        exec ${aarch64DarwinPkgs.python314}/bin/python3 ${./tests/check_wordcraft_cli.py} "$executable"
      '';
      todeskPackageCheck = aarch64DarwinPkgs.writeShellScript "todesk-package-check" ''
        set -euo pipefail
        export LC_ALL=C
        export PYTHONDONTWRITEBYTECODE=1
        export PYTHONNOUSERSITE=1
        selection="${self.packages.aarch64-darwin.todesk}"
        payload="${self.packages.aarch64-darwin.todesk.todeskPayload}"
        test ! -e "$selection/Applications"
        test ! -L "$selection/Applications"
        test -L "$selection/share/todesk/payload"
        test "$(${aarch64DarwinPkgs.coreutils}/bin/readlink "$selection/share/todesk/payload")" = "$payload"
        cd ${self}
        exec ${aarch64DarwinPkgs.python314}/bin/python3 -m tests.check_todesk \
          "$payload" "${self.packages.aarch64-darwin.todesk.version}"
      '';
      neomacsPackageCheck = aarch64DarwinPkgs.writeShellScript "neomacs-package-check" ''
        set -euo pipefail
        export LC_ALL=C

        package="${self.packages.aarch64-darwin.neomacs}"
        test "$package" = "${self.checks.aarch64-darwin.neomacs-overlay}"
        # Both options return before Lisp, logging, or GUI initialization.
        version="$("$package/bin/neomacs" --version)"
        [[ "$version" == Neomacs\ * ]]
        fingerprint="$("$package/bin/neomacs" --fingerprint)"
        [[ "$fingerprint" =~ ^[[:xdigit:]]{64}$ ]]
        test -s "$package/bin/neomacs-$fingerprint.pdump"
        application="$package/Applications/Neomacs.app"
        launcher="$application/Contents/MacOS/neomacs-launcher"
        test -x "$launcher"
        test -s "$application/Contents/Resources/neomacs.icns"
        test -s "$application/Contents/Resources/icon-NOTICE.txt"
        ${neomacsPkgs.libicns}/bin/icns2png --list \
          "$application/Contents/Resources/neomacs.icns" \
          | ${aarch64DarwinPkgs.gnugrep}/bin/grep -q '512x512'
        /usr/bin/plutil -lint "$application/Contents/Info.plist"
        /usr/bin/codesign --verify --deep --strict "$application"
        test "$("$launcher" --version)" = "$version"
        test "$("$launcher" --fingerprint)" = "$fingerprint"
        printf '%s\n' "$version"
      '';
      maintainerFor =
        system:
        let
          pkgs = import nixpkgs { inherit system; };
          python = pkgs.python314;
          pythonEnvironment = ''
            export PYTHONDONTWRITEBYTECODE=1
            export PYTHONNOUSERSITE=1
          '';
          maintainerCheck = pkgs.writeShellScript "nix-packages-maintainer-check" ''
            set -euo pipefail
            ${pythonEnvironment}
            export NIX_PACKAGES_BASH=${pkgs.bash}/bin/bash
            export PATH=${pkgs.lib.makeBinPath [ pkgs.coreutils ]}:"$PATH"
            cd ${self}
            ${pkgs.yq-go}/bin/yq eval '.' \
              .github/workflows/*.yml .github/actions/*/action.yml >/dev/null
            ${pkgs.actionlint}/bin/actionlint -shellcheck= .github/workflows/*.yml
            ${python}/bin/python3 --version
            if [[ "''${1:-}" == --active-ci ]]; then
              exec ${python}/bin/python3 -m scripts.check_active_ci
            fi
            exec ${python}/bin/python3 -m unittest discover -s tests
          '';
          makeUpdaterApp =
            name: module: source:
            let
              program = pkgs.writeShellScript "nix-packages-${name}" ''
                set -euo pipefail
                ${pythonEnvironment}
                ${pkgs.lib.optionalString (name == "update-ego-lite") ''
                  export NIX_PACKAGES_NIX_STORE=${pkgs.nix}/bin/nix-store
                ''}
                ${pkgs.lib.optionalString (name == "update-codex") ''
                  export NIX_PACKAGES_NIX=${pkgs.nix}/bin/nix
                ''}

                repository_root="$(cd -- "''${NIX_PACKAGES_REPOSITORY:-$PWD}" && pwd -P)"
                source_path="$repository_root/${source}"
                if [[ ! -f "$repository_root/flake.nix" || ! -f "$source_path" ]]; then
                  echo "error: run this updater from the nix-packages repository root" >&2
                  exit 2
                fi

                cd ${self}
                exec ${python}/bin/python3 -m ${module} "$@" --source "$source_path"
              '';
            in
            {
              type = "app";
              program = "${program}";
            };
          makeCachePublisher = name: script: {
            type = "app";
            program = "${pkgs.writeShellScript "nix-packages-push-${name}-cache" ''
              set -euo pipefail
              export NIX_PACKAGES_NIX=${pkgs.nix}/bin/nix
              export NIX_PACKAGES_NIX_STORE=${pkgs.nix}/bin/nix-store
              export NIX_PACKAGES_CACHIX=${pkgs.cachix}/bin/cachix
              export PATH=${pkgs.lib.makeBinPath [ pkgs.coreutils ]}:"$PATH"
              exec ${pkgs.bash}/bin/bash ${script} "$@"
            ''}";
          };
        in
        {
          devShell = pkgs.mkShellNoCC {
            packages = [
              python
              pkgs.nix
              pkgs.yq-go
              pkgs.actionlint
            ];
            shellHook = pythonEnvironment + ''
              export NIX_PACKAGES_BASH=${pkgs.bash}/bin/bash
            '';
          };
          checkApp = {
            type = "app";
            program = "${maintainerCheck}";
          };
          retryApp = {
            type = "app";
            program = "${pkgs.writeShellScript "nix-packages-retry-update-ci" ''
              set -euo pipefail
              ${pythonEnvironment}
              cd ${self}
              exec ${python}/bin/python3 -m scripts.retry_update_ci "$@"
            ''}";
          };
          updaterApps = {
            # Monitoring uses only official metadata; installer imports still
            # require native macOS signature and package tools.
            update-todesk =
              makeUpdaterApp "update-todesk" "scripts.update_todesk"
                "packages/todesk-source.json";
          }
          // nixpkgs.lib.optionalAttrs pkgs.stdenv.isDarwin {
            update-codex = makeUpdaterApp "update-codex" "scripts.update_codex" "packages/codex-source.json";
            push-codex-cache = makeCachePublisher "codex" ./scripts/push_codex_cache.sh;
            push-neomacs-cache = makeCachePublisher "neomacs" ./scripts/push_neomacs_cache.sh;
            update-neomacs = {
              type = "app";
              program = "${pkgs.writeShellScript "nix-packages-update-neomacs" ''
                set -euo pipefail
                export NIX_PACKAGES_NIX=${pkgs.nix}/bin/nix
                export PATH=${pkgs.lib.makeBinPath [ pkgs.coreutils ]}:"$PATH"
                exec ${pkgs.bash}/bin/bash ${./scripts/update_neomacs.sh} "$@"
              ''}";
            };
            update-ego-lite =
              makeUpdaterApp "update-ego-lite" "scripts.update_ego_lite"
                "packages/ego-lite-source.json";
            update-shardx-launcher =
              makeUpdaterApp "update-shardx-launcher" "scripts.update_shardx_launcher"
                "packages/shardx-launcher-source.json";
            update-wordcraft-cli =
              makeUpdaterApp "update-wordcraft-cli" "scripts.update_wordcraft_cli"
                "packages/wordcraft-cli-source.json";
          };
        };
      maintainer = forMaintainerSystems maintainerFor;
      codexBuildPkgs = import codex-build-nixpkgs { system = "aarch64-darwin"; };
      codexSourcePackage = codexBuildPkgs.callPackage ./packages/codex.nix { };
      codexOverlay = final: prev: {
        codex =
          if
            final.stdenv.hostPlatform.system == "aarch64-darwin"
            && final.lib.versionOlder prev.codex.version codexSourcePackage.version
          then
            codexSourcePackage
          else
            prev.codex;
      };
      egoLiteOverlay = final: _prev: {
        ego-lite = final.callPackage ./packages/ego-lite.nix { };
      };
      shardxLauncherOverlay = final: _prev: {
        shardx-launcher = final.callPackage ./packages/shardx-launcher.nix { };
      };
      wordcraftCliOverlay = final: _prev: {
        wordcraft-cli = final.callPackage ./packages/wordcraft-cli.nix { };
      };
      todeskOverlay = final: _prev: {
        todesk = final.callPackage ./packages/todesk.nix { };
      };
      # Keep the launcher and core on upstream's lock. A consumer's nixpkgs
      # follows edge or overlays must not change the output published by CI.
      neomacsPkgs = import neomacs.inputs.nixpkgs { system = "aarch64-darwin"; };
      neomacsPackage = neomacsPkgs.callPackage ./packages/neomacs.nix {
        upstream = neomacs.packages.aarch64-darwin.neomacs;
        upstreamSource = neomacs;
      };
      neomacsOverlay = final: _prev: {
        neomacs =
          assert final.stdenv.hostPlatform.system == "aarch64-darwin";
          neomacsPackage;
      };
    in
    {
      packages.aarch64-darwin = {
        codex = codexSourcePackage;
        ego-lite = aarch64DarwinPkgs.callPackage ./packages/ego-lite.nix { };
        shardx-launcher = aarch64DarwinPkgs.callPackage ./packages/shardx-launcher.nix { };
        wordcraft-cli = aarch64DarwinPkgs.callPackage ./packages/wordcraft-cli.nix { };
        todesk = aarch64DarwinPkgs.callPackage ./packages/todesk.nix { };
        neomacs = neomacsPackage;
      };

      checks.aarch64-darwin = {
        codex-selection = import ./tests/codex-selection.nix {
          pkgs = aarch64DarwinPkgs;
          source = codexSourcePackage;
          overlay = codexOverlay;
        };
        codex-runtime = codexSourcePackage.tests.stable-runtime;
        default-module-binary = import ./tests/default-module.nix {
          lib = nixpkgs.lib;
          pkgs = aarch64DarwinPkgs;
          module = self.darwinModules.default;
          expectedPackages = self.packages.aarch64-darwin;
          checkToDesk = false;
        };
        default-module = import ./tests/default-module.nix {
          lib = nixpkgs.lib;
          pkgs = aarch64DarwinPkgs;
          module = self.darwinModules.default;
          expectedPackages = self.packages.aarch64-darwin;
        };
        default-module-neomacs = import ./tests/default-module.nix {
          lib = nixpkgs.lib;
          pkgs = aarch64DarwinPkgs;
          module = self.darwinModules.default;
          expectedPackages = self.packages.aarch64-darwin;
          checkNeomacs = true;
        };
        ego-lite-package = self.packages.aarch64-darwin.ego-lite;
        ego-lite-overlay = (aarch64DarwinPkgs.extend egoLiteOverlay).ego-lite;
        shardx-launcher-package = self.packages.aarch64-darwin.shardx-launcher;
        shardx-launcher-overlay = (aarch64DarwinPkgs.extend shardxLauncherOverlay).shardx-launcher;
        wordcraft-cli-package = self.packages.aarch64-darwin.wordcraft-cli;
        wordcraft-cli-overlay = (aarch64DarwinPkgs.extend wordcraftCliOverlay).wordcraft-cli;
        todesk-package = self.packages.aarch64-darwin.todesk;
        todesk-overlay = (aarch64DarwinPkgs.extend todeskOverlay).todesk;
        todesk-module = import ./tests/todesk-module.nix {
          lib = nixpkgs.lib;
          pkgs = aarch64DarwinPkgs.extend todeskOverlay;
          module = self.darwinModules.todesk;
          expectedPackage = self.packages.aarch64-darwin.todesk;
        };
        wordcraft-cli-module =
          let
            evaluated = nixpkgs.lib.evalModules {
              modules = [
                {
                  options.nixpkgs.overlays = nixpkgs.lib.mkOption {
                    type = with nixpkgs.lib.types; listOf raw;
                    default = [ ];
                  };
                }
                self.darwinModules.wordcraft-cli
              ];
            };
          in
          (aarch64DarwinPkgs.appendOverlays evaluated.config.nixpkgs.overlays).wordcraft-cli;
        neomacs-package = self.packages.aarch64-darwin.neomacs;
        neomacs-overlay = (aarch64DarwinPkgs.extend neomacsOverlay).neomacs;
        neomacs-launcher = aarch64DarwinPkgs.callPackage ./tests/neomacs-launcher.nix {
          upstreamSource = neomacs;
        };
      };

      devShells = forMaintainerSystems (system: {
        default = maintainer.${system}.devShell;
        maintainer = maintainer.${system}.devShell;
      });

      apps = forMaintainerSystems (
        system:
        {
          maintainer-check = maintainer.${system}.checkApp;
          retry-update-ci = maintainer.${system}.retryApp;
        }
        // maintainer.${system}.updaterApps
        // nixpkgs.lib.optionalAttrs (system == "aarch64-darwin") {
          codex-package-check = {
            type = "app";
            program = "${codexBuildPkgs.writeShellScript "codex-package-check" ''
              set -euo pipefail
              test -e ${self.checks.aarch64-darwin.codex-selection}
              test -e ${self.checks.aarch64-darwin.codex-runtime}
              echo "Codex ${codexSourcePackage.version} package and overlay checks passed"
            ''}";
          };
          ego-lite-package-check = {
            type = "app";
            program = "${egoLitePackageCheck}";
          };
          ego-lite-ci-check = {
            type = "app";
            program = "${aarch64DarwinPkgs.writeShellScript "ego-lite-ci-check" ''
              set -euo pipefail
              export PATH=${
                aarch64DarwinPkgs.lib.makeBinPath [
                  aarch64DarwinPkgs.coreutils
                  aarch64DarwinPkgs.gitMinimal
                  aarch64DarwinPkgs.gnutar
                  aarch64DarwinPkgs.nix
                ]
              }
              exec ${aarch64DarwinPkgs.bash}/bin/bash ${./scripts/check_ego_lite_ci.sh}
            ''}";
          };
          shardx-launcher-package-check = {
            type = "app";
            program = "${shardxLauncherPackageCheck}";
          };
          wordcraft-cli-package-check = {
            type = "app";
            program = "${wordcraftCliPackageCheck}";
          };
          todesk-package-check = {
            type = "app";
            program = "${todeskPackageCheck}";
          };
          neomacs-package-check = {
            type = "app";
            program = "${neomacsPackageCheck}";
          };
          neomacs-finder-check = {
            type = "app";
            program = "${aarch64DarwinPkgs.callPackage ./tests/neomacs-finder.nix {
              upstreamSource = neomacs;
            }}";
          };
        }
      );

      overlays = {
        codex = codexOverlay;
        ego-lite = egoLiteOverlay;
        shardx-launcher = shardxLauncherOverlay;
        wordcraft-cli = wordcraftCliOverlay;
        todesk = todeskOverlay;
        neomacs = neomacsOverlay;
      };

      # Register the source once. Application selection stays in the consumer's
      # package list; lifecycle modules infer their defaults from that list.
      darwinModules.default = {
        imports = [
          self.darwinModules.codex
          self.darwinModules.ego-lite
          self.darwinModules.shardx-launcher
          self.darwinModules.wordcraft-cli
          self.darwinModules.todesk
          self.darwinModules.neomacs
        ];
      };

      darwinModules.codex =
        { lib, ... }:
        {
          nixpkgs.overlays = lib.mkAfter [ codexOverlay ];
        };

      darwinModules.ego-lite =
        { lib, ... }:
        {
          nixpkgs.overlays = lib.mkAfter [ egoLiteOverlay ];
        };

      darwinModules.shardx-launcher =
        { lib, ... }:
        {
          nixpkgs.overlays = lib.mkAfter [ shardxLauncherOverlay ];
        };

      darwinModules.wordcraft-cli =
        { lib, ... }:
        {
          nixpkgs.overlays = lib.mkAfter [ wordcraftCliOverlay ];
        };

      darwinModules.todesk =
        { lib, ... }:
        {
          imports = [ ./modules/todesk.nix ];
          nixpkgs.overlays = lib.mkAfter [ todeskOverlay ];
        };

      darwinModules.neomacs =
        { lib, ... }:
        {
          nixpkgs.overlays = lib.mkAfter [ neomacsOverlay ];
        };
    };
}
