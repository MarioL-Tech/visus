# The dashboard can consume a wake without Core, Wayland focus or wtype.
# Never replay OK if the dashboard may have acted but not answered.
if result=$(timeout 1 qs ipc -p "$VISUS_SHELL" call screensaver wake); then
    if [[ "$result" == true ]]; then
        exit 0
    fi
else
    result=unknown
fi
case "$1" in
    home) exec visusctl app.home '{}' ;;
    back) exec visusctl handset.press '{"button":"back"}' ;;
    menu) exec visusctl handset.press '{"button":"menu"}' ;;
    ok)
        if [[ "$result" == false ]]; then
            exec visusctl handset.press '{"button":"ok"}'
        fi
        ;;
    *) exit 1 ;;
esac
