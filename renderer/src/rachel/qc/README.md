# Rachel layout-collision test (v8)
Renders settled stills of EVERY scene type x variant x look with long Indonesian words (PERSETUJUAN, PENGAJUAN,
OPERASIONAL) and OCR-checks each beat: no word box clipped at the frame edge, no overlapping word boxes, no long word
only ever read truncated. Needs node (Remotion) + python with tesseract (rachel-shop venv has both deps).

    python3 gen_collide.py /tmp/collide            # props_<look>_<n>.json + manifest.json (needs dev asset server for photos)
    node collide.js /tmp/collide /tmp/collide/out  # stills (~9 min, 3 looks x 31 beats)
    python3 check_collide.py /tmp/collide /tmp/collide/out <dir with videoqc.py>   # exit 1 on any failure
