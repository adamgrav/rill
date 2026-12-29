{
  description = "Rill · a streaming HTTP/1.1 experiment in Blood";
  inputs.nixpkgs.url = "https://channels.nixos.org/nixpkgs-unstable/nixexprs.tar.zst";
  outputs = { nixpkgs, ... }: {
    devShells = nixpkgs.lib.genAttrs [ "aarch64-darwin" "x86_64-linux" ] (system:
      let
        pkgs = import nixpkgs { inherit system; };
        linux = pkgs.stdenv.hostPlatform.isLinux;
        cc = if linux then "${pkgs.clang}/bin/clang" else "/usr/bin/clang";
        withTls = pkgs.writeShellScript "rill-cc" ''
          export CPATH="${pkgs.openssl.dev}/include"
          export LIBRARY_PATH="${pkgs.openssl.out}/lib"
          exec ${cc} "$@"
        '';
        shell = tls: pkgs.mkShellNoCC {
          packages = [ (import ./nix/blood.nix { inherit pkgs; }) pkgs.just pkgs.python3 ]
            ++ pkgs.lib.optionals linux [ pkgs.clang pkgs.lld ]
            ++ pkgs.lib.optionals tls [ pkgs.openssl ];
          BLOOD_CC = if tls then "${withTls}" else cc;
          NIX_LDFLAGS = pkgs.lib.optionalString (linux && tls) "-rpath ${pkgs.openssl.out}/lib";
          shellHook = "unset DEVELOPER_DIR SDKROOT";
        };
      in {
        default = shell true;
        core = shell false;
        bench = (shell true).overrideAttrs (_: {
          RILL_CURL_INCLUDE = "${pkgs.curl.dev}/include";
          RILL_CURL_LIB = "${pkgs.curl.out}/lib";
        });
      });
  };
}
