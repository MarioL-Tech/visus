// Linux CLOCK_BOOTTIME, shared with the local Core. No wall-clock conversion.
#include <QQmlExtensionPlugin>
#include <qqml.h>
#include <time.h>

class PicksClock : public QObject {
    Q_OBJECT
public:
    Q_INVOKABLE double nowMs() const {
        timespec now{};
        if (clock_gettime(CLOCK_BOOTTIME, &now) != 0)
            return -1;
        return now.tv_sec * 1000.0 + now.tv_nsec / 1000000;
    }
};

class ClockPlugin : public QQmlExtensionPlugin {
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override {
        qmlRegisterType<PicksClock>(uri, 1, 0, "PicksClock");
    }
};

#include "clock.moc"
