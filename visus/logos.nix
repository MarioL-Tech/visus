# Official site assets, pinned by content. No downloads in the TV session.
{
  fetchurl,
  runCommand,
  imagemagick,
}:
let
  jellyfin = fetchurl {
    url = "https://raw.githubusercontent.com/jellyfin/jellyfin-ux/69a2b7b1237732a134dd501ff55b9404cf2d1601/branding/web/icon-transparent.png";
    hash = "sha256-86Ern99bXfzzjSscsu6/ssVbM9Pbild2Qg/rSusjD/w=";
  };
  youtube = fetchurl {
    url = "https://www.gstatic.com/youtube/img/branding/favicon/favicon_192x192_v2.png";
    hash = "sha256-Ngx9QctP6rxSmceeB9DlH3+RD5OBEiCl2Cond5Kz6TU=";
  };
  netflix = fetchurl {
    url = "https://assets.nflxext.com/us/ffe/siteui/common/icons/nficon2016.png";
    hash = "sha256-c0H3uLCuPA2krqVZ78MfC1PZ253SkWZP3PfWGP2V7Yo=";
  };
  prime = fetchurl {
    url = "https://m.media-amazon.com/images/G/01/digital/video/web/logo-min-remaster.png";
    hash = "sha256-OiO7tJXTWVltkPbP/653PN5mBi3eeqUJea/JYZrd2V0=";
  };
  disney = fetchurl {
    name = "disney-plus.png";
    url = "https://cnbl-cdn.bamgrid.com/assets/e41a64255b8a5840df6162a10642ad98f42a80d3ca8aeb5ebcd70f74d096c0b0/original";
    hash = "sha256-5BpkJVuKWEDfYWKhBkKtmPQqgNPKiutevNcPdNCWwLA=";
  };
  spotify = fetchurl {
    url = "https://open.spotifycdn.com/cdn/images/icons/Spotify_MWP_512.50dd387d.png";
    hash = "sha256-UN04fb0rX3/viS/+4flfsII6qA5p/whyl8PqyaV3cYY=";
  };
  joyn = fetchurl {
    url = "https://www.joyn.at/icons/apple-touch-icon-1024x1024.png";
    hash = "sha256-jgmk3SRkeBzLBuWASXDnUSUtfQjY+22cDNUOv8zTG+8=";
  };
in
runCommand "visus-logos" { nativeBuildInputs = [ imagemagick ]; } ''
  mkdir "$out"
  cp ${jellyfin} "$out/jellyfin.png"
  cp ${youtube} "$out/youtube.png"
  cp ${netflix} "$out/netflix.png"
  cp ${prime} "$out/prime.png"
  cp ${disney} "$out/disney.png"

  # Drop only the outer tile background, preserving the dark Spotify waves.
  magick ${spotify} -shave 6x6 -alpha set -fuzz 12% -fill none \
    -draw 'alpha 0,0 floodfill' -trim +repage "$out/spotify.png"
  # Joyn supplies a white wordmark on black. Use its brightness as opacity.
  magick ${joyn} -alpha copy -channel RGB -fill white -colorize 100 +channel \
    -trim +repage "$out/joyn.png"
''
