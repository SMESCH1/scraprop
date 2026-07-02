from scraprop import notify


def _row(nb="Belgrano", score=8, price=120000, surf=95, summary="+jardin", status="activa"):
    return {"neighbourhood": nb, "score": score, "price_usd": price,
            "surface_m2": surf, "summary": summary, "status": status, "url": "https://x"}


def test_format_top5_empty_is_sin_novedades():
    out = notify.format_top5([], n_new=0)
    assert "Sin novedades" in out


def test_format_top5_marks_new_rows():
    rows = [_row(nb="Belgrano"), _row(nb="Nunez")]
    out = notify.format_top5(rows, n_new=1)
    lines = [l for l in out.splitlines() if "Belgrano" in l or "Nunez" in l]
    belgrano = next(l for l in lines if "Belgrano" in l)
    nunez = next(l for l in lines if "Nunez" in l)
    assert "🆕" in belgrano       # la nueva lleva marca
    assert "🆕" not in nunez      # el relleno no


def test_format_top5_all_new():
    out = notify.format_top5([_row(), _row()], n_new=2)
    assert out.count("🆕") == 2
