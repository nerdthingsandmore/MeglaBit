// Convert the project's approved square PNG to the Windows resource format.
#include <QImage>
#include <QImageWriter>
int main(int argc, char **argv) {
    if (argc != 3) return 1;
    const QImage logo(argv[1]);
    if (logo.isNull() || logo.width() != logo.height()) return 2;
    QImageWriter icon(argv[2], "ico");
    return icon.write(logo.scaled(256, 256, Qt::KeepAspectRatio, Qt::SmoothTransformation)) ? 0 : 3;
}
