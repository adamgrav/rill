{
  description = "Rill · a streaming HTTP/1.1 experiment in Blood";
  inputs.nixpkgs.url = "https://channels.nixos.org/nixpkgs-unstable/nixexprs.tar.zst";
  outputs = { nixpkgs, ... }: {
    devShells = nixpkgs.lib.genAttrs [ "aarch64-darwin" "x86_64-linux" ] (system:
      let
        pkgs = import nixpkgs { inherit system; };
        linux = pkgs.stdenv.hostPlatform.isLinux;
        shell = tls: pkgs.mkShellNoCC {
          packages = [ (import ./nix/blood.nix { inherit pkgs; }) pkgs.just pkgs.python3 ]
            ++ pkgs.lib.optionals linux [ pkgs.clang pkgs.lld ]
            ++ pkgs.lib.optionals tls [ pkgs.openssl ];
          BLOOD_CC = if linux then "clang" else "/usr/bin/clang";
          shellHook = "unset DEVELOPER_DIR SDKROOT\n" + pkgs.lib.optionalString tls ''
            export CPATH="${pkgs.openssl.dev}/include''${CPATH:+:$CPATH}"
            export LIBRARY_PATH="${pkgs.openssl.out}/lib''${LIBRARY_PATH:+:$LIBRARY_PATH}"
          '';
        };
      in {
        default = shell true;
        core = shell false;
      });
  };
}
