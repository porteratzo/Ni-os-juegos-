// Party photo (M7, ARCHITECTURE.md D10): snapshot of the TV picture, saved by the vision service.
// The QR code is shown only once the photo has a share link. Sharing is set on the server with
// KIDSAR_PHOTO_SHARE (docs/PHOTO_SHARING.md); with none, the TV says the photo was saved.

/** Snapshot the canvas as JPEG and POST it. Resolves to the server's {id, status, url}. */
export async function takePhoto(canvas, fetchFn = fetch) {
  const blob = await new Promise((res) => canvas.toBlob(res, "image/jpeg", 0.92));
  const r = await fetchFn("/api/photo", { method: "POST", body: blob, headers: { "content-type": "image/jpeg" } });
  if (!r.ok) throw new Error(`photo upload to the NUC failed: ${r.status}`);
  return r.json();
}

/** Poll until the photo has a share link or the upload ended. Resolves to the final status. */
export async function waitForLink(id, { fetchFn = fetch, every = 500, timeout = 20000, sleep } = {}) {
  sleep = sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const end = Date.now() + timeout;
  for (;;) {
    const st = await (await fetchFn(`/api/photo/${id}`)).json();
    if (st.status !== "uploading" || Date.now() > end) return st;
    await sleep(every);
  }
}
