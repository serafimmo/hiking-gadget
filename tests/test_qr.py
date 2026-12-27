"""The QR encoder against a reference encoder and real decoders."""
import pytest

from ui import qr

WIFI = b"WIFI:T:WPA;S:HIKE;P:12345678;;"
URL = b"http://192.168.4.1"
TEXTS = (b"A", WIFI, URL, bytes(range(32, 64)), b"x" * 17, b"y" * 18, b"z" * 32, b"w" * 53,
         b"v" * 78)


def image(rows, scale=4, quiet=4):
    np = pytest.importorskip("numpy")
    a = np.array([list(r) for r in rows], dtype="uint8")
    a = np.pad(a, quiet)
    return np.kron(255 * (1 - a), np.ones((scale, scale), dtype="uint8"))


def test_sizes_and_limits():
    assert len(qr.encode(b"x" * 17)) == 21 and len(qr.encode(b"x" * 18)) == 25
    assert len(qr.encode(b"x" * 32)) == 25 and len(qr.encode(b"x" * 33)) == 29
    assert len(qr.encode(b"x" * 78)) == 33
    with pytest.raises(ValueError):
        qr.encode(b"x" * 79)


def reference(data, mask=None):
    qrcode = pytest.importorskip("qrcode")
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=0, mask_pattern=mask)
    q.add_data(qrcode.util.QRData(data, mode=qrcode.util.MODE_8BIT_BYTE))
    q.make(fit=True)
    return [[int(v) for v in row] for row in q.modules]


@pytest.mark.parametrize("data", TEXTS)
def test_every_mask_matches_the_reference_module_by_module(data):
    for mask in range(8):
        assert [list(r) for r in qr.encode(data, mask)] == reference(data, mask), mask


def test_best_mask_has_the_lowest_penalty():
    for data in TEXTS:
        size = len(qr.encode(data))
        scores = [qr._penalty(qr.encode(data, m), size) for m in range(8)]
        assert qr._penalty(qr.encode(data), size) == min(scores)


@pytest.mark.parametrize("data", TEXTS)
def test_opencv_reads_it(data):
    cv2 = pytest.importorskip("cv2")
    assert cv2.QRCodeDetector().detectAndDecode(image(qr.encode(data)))[0].encode() == data


@pytest.mark.parametrize("data", TEXTS)
def test_zbar_reads_it(data):
    try:
        from pyzbar import pyzbar
    except Exception:                               # the package or its native library
        pytest.skip("pyzbar is not available")
    found = pyzbar.decode(image(qr.encode(data)))
    assert [f.data for f in found] == [data]


def test_every_password_fits_version_two():
    for pw in ("00000000", "99999999", "48151623"):
        assert len(qr.encode(("WIFI:T:WPA;S:HIKE;P:%s;;" % pw).encode())) == 25
