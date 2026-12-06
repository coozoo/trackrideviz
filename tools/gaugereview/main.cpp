// Pictures for comparing gauges side by side (see gaugereview.pro).
//
// --sheet: every gauge in a folder on contact sheets, 24 to a picture.
// (With RTV_REVIEW_TILES set, street maps are fetched for gauges that show one.)
// --pairs: for each entry of a mapping file
//     [{"theirs": "<folder>", "ours": "<folder>", "channel": "speed", "note": "..."}]
// the two gauges at three moments of the sample ride, and index.html showing
// them row by row.
// --templates: for each entry of [{"theirs": "<template>", "ours": "<template>"}]
// the two templates drawn on a 1920 x 1080 frame at one moment of the sample
// ride (ours alone when "theirs" is empty). "library:" gauges are looked up in their gauge folder, "bundled:"
// ones in ours.

#include "gauge/gaugefile.h"
#include "gauge/gaugerenderer.h"
#include "gauge/veggaugeimporter.h"
#include "laps/lapengine.h"
#include "maps/tilestore.h"
#include "overlay/gaugetemplate.h"
#include "telemetry/channelids.h"
#include "telemetry/channel.h"
#include "telemetry/demosession.h"
#include "telemetry/derivedchannels.h"

#include <QDateTime>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QGuiApplication>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPainter>
#include <QTimer>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <memory>

namespace
{
const double kMoments[] = {60.0, DemoSession::ShowcaseTime, 420.0};

TelemetrySessionPtr sampleRide()
{
    auto demo = std::make_shared<TelemetrySession>(*DemoSession::create());
    // a clock, and what a car's logger adds, made up from the ride: for clocks and motorsport gauges
    demo->setStartUtc(QDateTime(QDate(2026, 6, 14), QTime(7, 42, 10), Qt::UTC));
    demo->setUtcOffsetSeconds(3 * 3600);
    const Channel *speed = demo->channel(ChannelId::Speed);
    const Channel *heading = demo->channel(ChannelId::Heading);
    const Channel *sideways = demo->channel(ChannelId::GForceLateral);
    if (speed)
        {
            Channel &rpm = demo->channelForWriting("engineRpm", "rpm");
            Channel &gear = demo->channelForWriting("gear", QString());
            Channel &throttle = demo->channelForWriting("throttlePosition", "%");
            Channel &steering = demo->channelForWriting("steeringAngle", "deg");
            Channel &lean = demo->channelForWriting(ChannelId::LeanAngle, "deg");
            double previous = speed->valueAtIndex(0);
            for (int i = 0; i < speed->count(); ++i)
                {
                    const double t = speed->timeAt(i);
                    const double v = speed->valueAtIndex(i) * 3.6;
                    const int g = std::clamp(int(v / 9.0) + 1, 1, 6);
                    gear.append(t, g);
                    rpm.append(t, 1500.0 + std::fmod(v, 9.0) / 9.0 * 5500.0);
                    throttle.append(t, std::clamp(50.0 + (v - previous) * 25.0, 0.0, 100.0));
                    const double turn = heading ? std::sin(heading->valueAt(t) * 0.05) : 0.0;
                    steering.append(t, turn * 90.0);
                    // leaning as far as balances the turn
                    lean.append(t, sideways ? std::atan(sideways->valueAt(t)) * 180.0 / 3.14159265358979 : turn * 30.0);
                    previous = v;
                }
        }
    const TelemetrySessionPtr ride = DerivedChannels::complete(demo);
    // laps and sectors too, for lap gauges
    return LapEngine::apply(ride, LapEngine::lineAt(*ride, 20.0),
                            {LapEngine::lineAt(*ride, 110.0), LapEngine::lineAt(*ride, 210.0)});
}

// A drone's flight for gauges of flying: on the ground at 300 m for half a minute, up to 120 m
// above it, out about 1.5 km and back, and down again; ten minutes.
TelemetrySessionPtr sampleFlight()
{
    auto flight = std::make_shared<TelemetrySession>();
    flight->setStartUtc(QDateTime(QDate(2026, 6, 14), QTime(7, 42, 10), Qt::UTC));
    flight->setUtcOffsetSeconds(3 * 3600);
    Channel &lat = flight->channelForWriting(ChannelId::PositionLat, "deg");
    Channel &lon = flight->channelForWriting(ChannelId::PositionLon, "deg");
    Channel &elevation = flight->channelForWriting(ChannelId::Elevation, "m");
    const double metersPerDegree = 111320.0;
    double north = 0.0;
    double east = 0.0;
    for (int t = 0; t <= 600; ++t)
        {
            // out to the north-east until 300 s, back until 560 s
            const double v = t < 40 ? 0.0 : t < 300 ? 6.0 : t < 560 ? -6.0 : 0.0;
            north += v * 0.5;
            east += v * 0.866;
            const double up = t < 30 ? 0.0 : t < 90 ? (t - 30) * 2.0 : t < 540 ? 120.0 + 15.0 * std::sin((t - 90) / 60.0)
                              : std::max(0.0, 120.0 - (t - 540) * 2.0);
            lat.append(t, 50.0 + north / metersPerDegree);
            lon.append(t, 10.0 + east / (metersPerDegree * std::cos(50.0 * 3.14159265358979 / 180.0)));
            elevation.append(t, 300.0 + up);
        }
    return DerivedChannels::complete(flight);
}

// A skydive over a field at 300 m, recorded from the ground as a real one is: up in the plane
// (squeezed into 40 s), out 4000 m above the field, falling at 55 m/s, the canopy open at 1500 m,
// down at 5 m/s; landed after six and a half minutes.
TelemetrySessionPtr sampleJump()
{
    auto jump = std::make_shared<TelemetrySession>();
    jump->setStartUtc(QDateTime(QDate(2026, 6, 14), QTime(9, 12, 0), Qt::UTC));
    jump->setUtcOffsetSeconds(3 * 3600);
    Channel &lat = jump->channelForWriting(ChannelId::PositionLat, "deg");
    Channel &lon = jump->channelForWriting(ChannelId::PositionLon, "deg");
    Channel &elevation = jump->channelForWriting(ChannelId::Elevation, "m");
    double height = 0.0;
    for (int t = 0; t <= 600; ++t)
        {
            if (t <= 40)
                {
                    height = 4000.0 * t / 40.0;
                }
            else if (t >= 45)
                {
                    height = std::max(0.0, height - (height > 1500.0 ? 55.0 : 5.0));
                }
            // drifting with the wind, 8 m/s to the east
            lat.append(t, 50.0);
            lon.append(t, 10.0 + 8.0 * t / (111320.0 * std::cos(50.0 * 3.14159265358979 / 180.0)));
            elevation.append(t, 300.0 + height);
        }
    return DerivedChannels::complete(jump);
}

// The first channel the gauge was made for that the sample ride has.
QString channelFor(const Gauge &gauge, const QString &wanted, const TelemetrySessionPtr &ride)
{
    if (!wanted.isEmpty())
        {
            return wanted;
        }
    for (const QString &type : gauge.supportedTypes)
        {
            if (ride->channel(type))
                {
                    return type;
                }
        }
    return ChannelId::Speed;
}

// The gauge fitted into a square of `size`, on a dark checked ground so
// transparent parts show.
// what the gauge of the row being drawn reads in: the units the gauge it replaces was made for
Units g_units;

void paint(QPainter &painter, const Gauge &gauge, const QString &channel, const TelemetrySessionPtr &ride,
           double time, int size)
{
    const int cell = 16;
    for (int y = 0; y < size; y += cell)
        {
            for (int x = 0; x < size; x += cell)
                {
                    painter.fillRect(x, y, cell, cell, ((x + y) / cell) % 2 ? QColor(70, 78, 70) : QColor(60, 66, 60));
                }
        }
    if (gauge.isEmpty())
        {
            painter.setPen(Qt::white);
            painter.drawText(QRect(0, 0, size, size), Qt::AlignCenter, "missing");
            return;
        }
    const double scale = std::min(size / gauge.size.width(), size / gauge.size.height()) * 0.92;
    const QSizeF shown = gauge.size * scale;
    const QRectF target(QPointF((size - shown.width()) / 2.0, (size - shown.height()) / 2.0), shown);
    painter.setRenderHint(QPainter::Antialiasing);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    const BoundGauge bound(gauge, channel, ride, g_units, GaugeTheme());
    bound.render(painter, target, time);
}

QImage render(const Gauge &gauge, const QString &channel, const TelemetrySessionPtr &ride, double time, int size)
{
    QImage image(size, size, QImage::Format_ARGB32_Premultiplied);
    QPainter painter(&image);
    paint(painter, gauge, channel, ride, time, size);
    return image;
}

Gauge load(const QString &folder)
{
    Gauge gauge;
    QString error;
    if (!GaugeFile::load(folder, &gauge, &error))
        {
            std::fprintf(stderr, "%s: %s\n", qPrintable(folder), qPrintable(error));
        }
    // as the library does: gauges imported earlier keep the other program's channel names
    VegGaugeImporter::mapChannels(&gauge);
    return gauge;
}

int sheets(const QString &folder, const QString &out)
{
    const TelemetrySessionPtr ride = sampleRide();
    QDir().mkpath(out);
    const QStringList names = QDir(folder).entryList(QDir::Dirs | QDir::NoDotAndDotDot, QDir::Name | QDir::IgnoreCase);
    const int perSheet = 24;
    const int columns = 6;
    const int size = 200;
    const int label = 18;
    for (int first = 0; first < names.size(); first += perSheet)
        {
            const int count = std::min(perSheet, int(names.size()) - first);
            const int rows = (count + columns - 1) / columns;
            QImage sheet(columns * size, rows * (size + label), QImage::Format_ARGB32_Premultiplied);
            sheet.fill(QColor(30, 30, 30));
            QPainter painter(&sheet);
            for (int i = 0; i < count; ++i)
                {
                    const QString name = names.at(first + i);
                    const Gauge gauge = load(folder + "/" + name);
                    const QPoint at((i % columns) * size, (i / columns) * (size + label));
                    painter.drawImage(at, render(gauge, channelFor(gauge, QString(), ride), ride, DemoSession::ShowcaseTime, size));
                    painter.setPen(Qt::white);
                    painter.drawText(QRect(at.x(), at.y() + size, size, label), Qt::AlignCenter,
                                     QString("%1 %2").arg(first + i + 1).arg(name));
                }
            const QString file = QString("%1/sheet%2.png").arg(out).arg(first / perSheet + 1, 2, 10, QChar('0'));
            sheet.save(file);
            std::printf("%s\n", qPrintable(file));
        }
    return 0;
}

QString escaped(const QString &text)
{
    return text.toHtmlEscaped();
}

int pairs(const QString &mappingFile, const QString &theirs, const QString &ours, const QString &out)
{
    QFile file(mappingFile);
    if (!file.open(QIODevice::ReadOnly))
        {
            std::fprintf(stderr, "cannot read %s\n", qPrintable(mappingFile));
            return 1;
        }
    const QJsonArray mapping = QJsonDocument::fromJson(file.readAll()).array();
    const TelemetrySessionPtr sample = sampleRide();
    const TelemetrySessionPtr flight = sampleFlight();
    const TelemetrySessionPtr jump = sampleJump();
    QDir().mkpath(out + "/img");
    QString html = "<!doctype html><html><head><meta charset='utf-8'><title>Gauge review</title><style>"
                   "body{background:#1e1e1e;color:#ddd;font:14px sans-serif;margin:16px}"
                   "table{border-collapse:collapse}td{padding:6px;vertical-align:top;border-bottom:1px solid #444}"
                   "img{width:220px;height:220px;display:inline-block;margin-right:4px}"
                   "h3{margin:4px 0}.n{color:#999;max-width:260px}"
                   "</style></head><body><h1>Gauge review</h1>"
                   "<p>Left: the gauge it replaces. Right: ours. Same sample data, three moments. These are snapshots; the gauges themselves are drawings.</p><table>";
    int row = 0;
    for (const QJsonValue &value : mapping)
        {
            const QJsonObject entry = value.toObject();
            const QString theirName = entry.value("theirs").toString();
            const QString ourName = entry.value("ours").toString();
            const Gauge their = load(theirs + "/" + theirName);
            const Gauge our = ourName.isEmpty() ? Gauge() : load(ours + "/" + ourName);
            // "data": "flight" for gauges of flying, "jump" for a skydive; "units": "imperial" for theirs in feet and miles
            const QString data = entry.value("data").toString();
            const TelemetrySessionPtr ride = data == "flight" ? flight : data == "jump" ? jump : sample;
            const bool imperial = entry.value("units").toString() == "imperial";
            g_units = Units();
            g_units.speed = imperial ? Units::MilesPerHour : Units::KilometersPerHour;
            g_units.length = imperial ? Units::Imperial : Units::Metric;
            g_units.temperature = imperial ? Units::Fahrenheit : Units::Celsius;
            const QString channel = channelFor(their, entry.value("channel").toString(), ride);
            ++row;
            html += QString("<tr><td><h3>%1. %2</h3><div class='n'>theirs: %3<br>channel: %4<br>%5</div></td>")
                    .arg(row).arg(escaped(ourName.isEmpty() ? QString("(not made yet)") : ourName), escaped(theirName),
                                  escaped(channel), escaped(entry.value("note").toString()));
            for (const bool mine : {false, true})
                {
                    html += "<td>";
                    for (int m = 0; m < 3; ++m)
                        {
                            // twice the size shown, so it is sharp on any screen and when zoomed
                            const QString name = QString("img/%1-%2-%3.png").arg(row, 3, 10, QChar('0')).arg(mine ? "ours" : "theirs").arg(m);
                            render(mine ? our : their, channel, ride, kMoments[m], 880).save(out + "/" + name);
                            html += QString("<img src='%1'>").arg(name);
                        }
                    html += "</td>";
                }
            html += "</tr>";
        }
    html += "</table></body></html>";
    QFile index(out + "/index.html");
    if (!index.open(QIODevice::WriteOnly))
        {
            return 1;
        }
    index.write(html.toUtf8());
    std::printf("%d pairs: %s/index.html\n", row, qPrintable(out));
    return 0;
}
// A template drawn on a plain frame; its gauges come from `theirs` or `ours`
// by the prefix of their id.
QImage renderTemplate(const QString &file, const QString &theirs, const QString &ours, const TelemetrySessionPtr &ride)
{
    QImage frame(1920, 1080, QImage::Format_ARGB32_Premultiplied);
    QPainter painter(&frame);
    QLinearGradient ground(0, 0, 0, frame.height());
    ground.setColorAt(0.0, QColor(96, 118, 140));
    ground.setColorAt(0.55, QColor(120, 128, 120));
    ground.setColorAt(1.0, QColor(70, 72, 70));
    painter.fillRect(frame.rect(), ground);
    painter.setRenderHint(QPainter::Antialiasing);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    GaugeTemplate gaugeTemplate;
    QString error;
    if (!TemplateFile::load(file, &gaugeTemplate, &error))
        {
            painter.setPen(Qt::white);
            painter.drawText(frame.rect(), Qt::AlignCenter, file.isEmpty() ? QString("(not made yet)") : error);
            return frame;
        }
    for (const OverlayItem &item : gaugeTemplate.overlayItems(double(frame.width()) / frame.height()))
        {
            const QString name = item.gaugeId.section(':', 1);
            const Gauge gauge = load((item.gaugeId.startsWith("bundled:") ? ours : theirs) + "/" + name);
            if (gauge.isEmpty())
                {
                    continue;
                }
            const double height = item.height * frame.height();
            const QRectF target(item.x * frame.width(), item.y * frame.height(),
                                height * gauge.size.width() / gauge.size.height(), height);
            const BoundGauge bound(gauge, VegGaugeImporter::channelFor(item.channel), ride, Units(), gaugeTemplate.theme);
            bound.render(painter, target, DemoSession::ShowcaseTime);
        }
    return frame;
}

int templates(const QStringList &args)
{
    QFile file(args.at(0));
    if (!file.open(QIODevice::ReadOnly))
        {
            std::fprintf(stderr, "cannot read %s\n", qPrintable(args.at(0)));
            return 1;
        }
    const QJsonArray mapping = QJsonDocument::fromJson(file.readAll()).array();
    const TelemetrySessionPtr sample = sampleRide();
    const TelemetrySessionPtr flight = sampleFlight();
    const TelemetrySessionPtr jump = sampleJump();
    const QString out = args.at(5);
    QDir().mkpath(out + "/img");
    QString html = "<!doctype html><html><head><meta charset='utf-8'><title>Template review</title><style>"
                   "body{background:#1e1e1e;color:#ddd;font:14px sans-serif;margin:16px}"
                   "img{width:49%;display:inline-block;margin-right:4px}h3{margin:14px 0 4px}"
                   "</style></head><body><h1>Template review</h1>"
                   "<p>Left: the template it replaces. Right: ours. Same sample data, same moment.</p>";
    int row = 0;
    for (const QJsonValue &value : mapping)
        {
            const QJsonObject entry = value.toObject();
            const QString theirName = entry.value("theirs").toString();
            const QString ourName = entry.value("ours").toString();
            // "data": "flight" or "jump" as for gauges
            const QString data = entry.value("data").toString();
            const TelemetrySessionPtr ride = data == "flight" ? flight : data == "jump" ? jump : sample;
            ++row;
            html += QString("<h3>%1. %2 <span style='color:#999;font-weight:normal'>- %3</span></h3>")
                    .arg(row).arg(escaped(ourName), theirName.isEmpty() ? QString("a layout of our own, nothing to compare with")
                                  : "theirs: " + escaped(theirName));
            for (const bool mine : {false, true})
                {
                    if (!mine && theirName.isEmpty())
                        {
                            continue;
                        }
                    const QString name = QString("img/%1-%2.jpg").arg(row, 3, 10, QChar('0')).arg(mine ? "ours" : "theirs");
                    const QString source = mine ? (ourName.isEmpty() ? QString() : args.at(4) + "/" + ourName + ".json")
                                           : args.at(2) + "/" + theirName + ".json";
                    renderTemplate(source, args.at(1), args.at(3), ride).save(out + "/" + name, "JPG", 90);
                    html += QString("<a href='%1'><img src='%1'></a>").arg(name);
                }
        }
    html += "</body></html>";
    QFile index(out + "/index.html");
    if (!index.open(QIODevice::WriteOnly))
        {
            return 1;
        }
    index.write(html.toUtf8());
    std::printf("%d pairs: %s/index.html\n", row, qPrintable(out));
    return 0;
}
}

int run(const QStringList &args)
{
    if (args.size() == 3 && args.first() == "--sheet")
        {
            return sheets(args.at(1), args.at(2));
        }
    if (args.size() == 5 && args.first() == "--pairs")
        {
            return pairs(args.at(1), args.at(2), args.at(3), args.at(4));
        }
    if (args.size() == 7 && args.first() == "--templates")
        {
            return templates(args.mid(1));
        }
    std::fprintf(stderr, "usage: gaugereview --sheet <gauge folders> <out>\n"
                 "       gaugereview --pairs <mapping.json> <their gauges> <our gauges> <out>\n"
                 "       gaugereview --templates <mapping.json> <their gauges> <their templates> <our gauges> <our templates> <out>\n");
    return 2;
}

int main(int argc, char *argv[])
{
    QGuiApplication app(argc, argv);
    const QStringList args = app.arguments().mid(1);
    if (qEnvironmentVariableIsSet("RTV_REVIEW_TILES"))
        {
            // street maps too: a first pass asks for the tiles, they are waited for, then the real pass
            // the variable's value names the map (an id of TileStore::providers())
            const TileStore::Provider provider = TileStore::provider(qEnvironmentVariable("RTV_REVIEW_TILES"));
            TileStore::instance()->setSource(provider.urlTemplate, provider.attribution, provider.maxZoom);
            TileStore::instance()->setDownloads(true);
            run(args);
            QEventLoop loop;
            QTimer quiet;
            quiet.setSingleShot(true);
            QObject::connect(&quiet, &QTimer::timeout, &loop, &QEventLoop::quit);
            QObject::connect(TileStore::instance(), &TileStore::arrived, &quiet, [&quiet]() { quiet.start(3000); });
            quiet.start(8000);
            loop.exec();
        }
    return run(args);
}
