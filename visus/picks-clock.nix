{ runCommandCC, pkg-config, qt6 }:

# A private directory import, not an addition to the session's QML search path.
runCommandCC "visus-picks-clock"
  {
    nativeBuildInputs = [ pkg-config ];
    buildInputs = [ qt6.qtdeclarative ];
    dontWrapQtApps = true;
  }
  ''
    mkdir -p "$out/native"
    cp ${./picks-clock.cpp} clock.cpp
    ${qt6.qtbase}/libexec/moc $(pkg-config --cflags-only-I Qt6Qml) clock.cpp -o clock.moc
    $CXX -std=c++17 -fPIC -shared clock.cpp $(pkg-config --cflags --libs Qt6Qml) \
      -o "$out/native/libpicksclock.so"
    echo 'plugin picksclock' > "$out/native/qmldir"
    cat > "$out/Clock.qml" <<'EOF'
    import "native"
    PicksClock {}
    EOF
  ''
