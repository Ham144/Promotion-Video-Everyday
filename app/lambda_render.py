"""AWS Lambda Remotion render path for Rachel shorts (11 Dec 2026). FEATURE FLAG, DEFAULT OFF.

config.json -> video.lambda.enabled=false keeps every render on the VPS renderer (/render/rachel-motion on :3005).
Nothing here runs, imports AWS libraries or touches AWS until the flag is true. See docs/ARCHITECTURE.md for the setup steps.

When enabled, motion.render_remote() calls render() below instead of the VPS renderer:
  1. upload the render assets (brand photos, optional AI clip) to the Remotion S3 bucket under rachel-assets/<render-key>/
     and replace local paths with presigned HTTPS URLs (Lambda cannot read the VPS disk or localhost);
  2. renderMediaOnLambda via the official Python SDK (pip install remotion-lambda) with the same props the VPS renderer gets;
  3. poll progress, refuse to continue if the reported cost exceeds video.lambda.max_usd_per_render, download the MP4.
On ANY Lambda error the caller falls back to the VPS renderer (see motion.render_remote), so a misconfigured AWS
account can never fail a paid order by itself.
Credentials: standard AWS env vars in shop.env (REMOTION_AWS_ACCESS_KEY_ID / REMOTION_AWS_SECRET_ACCESS_KEY, the names the
Remotion SDK reads). Never hard-code them here.
"""
import hashlib, json, os, time, urllib.request
import core


class LambdaUnavailable(Exception):
    pass


def conf():
    return ((core.cfg().get('video') or {}).get('lambda') or {})


def enabled():
    c = conf()
    return bool(c.get('enabled') and c.get('function_name') and c.get('serve_url') and core.secret('REMOTION_AWS_ACCESS_KEY_ID'))


def _s3():
    try:
        import boto3  # optional dependency, only needed when the flag is on
    except ImportError as e:
        raise LambdaUnavailable('boto3 not installed (venv/bin/pip install boto3 remotion-lambda)') from e
    return boto3.client('s3', region_name=conf().get('region') or 'us-east-1',
                        aws_access_key_id=core.secret('REMOTION_AWS_ACCESS_KEY_ID'),
                        aws_secret_access_key=core.secret('REMOTION_AWS_SECRET_ACCESS_KEY'))


def _bucket():
    b = conf().get('bucket') or ''
    if not b:
        raise LambdaUnavailable('video.lambda.bucket not set (the remotionlambda-<region>-xxxx bucket created by `npx remotion lambda sites create`)')
    return b


def upload_assets(files, key, keys=None):
    """files = {'photos': {id: local_path}, 'clip': local_path?} -> same shape with presigned HTTPS URLs (1 hour).
    Uploaded S3 keys are appended to keys (deleted after the render)."""
    s3, bucket = _s3(), _bucket()
    out = {'photos': {}}
    keys = [] if keys is None else keys

    def put(path, tag):
        name = 'rachel-assets/%s/%s-%s' % (key, tag, os.path.basename(path))
        s3.upload_file(path, bucket, name)
        keys.append(name)
        return s3.generate_presigned_url('get_object', Params={'Bucket': bucket, 'Key': name}, ExpiresIn=3600)
    for pid, path in (files.get('photos') or {}).items():
        out['photos'][pid] = put(path, pid)
    if files.get('clip'):
        out['clip'] = put(files['clip'], 'clip')
    return out


def _cleanup(bucket, keys):
    try:
        s3 = _s3()
        for k in keys:
            if k:
                s3.delete_object(Bucket=bucket, Key=k)
    except Exception:
        pass


def render(props, files, output_path, timeout_s=600):
    """-> {'ok': True, 'engine': 'lambda', 'cost_usd': float, 'secs': float, 'frames': int}. Raises on any problem (caller falls back).
    Same inputProps shape and encoder settings as the VPS route /render/rachel-motion (server.js): {...props, assets:{clipFrames, photos, clip}},
    muted h264, x264 veryfast, crf 20, jpeg frames. The MP4 is downloaded to output_path (delivery stays on our server) and the S3 copies
    (output + uploaded assets) are deleted right after; delete_after='1-day' is a backstop via the bucket's folder-expiry lifecycle rules."""
    if not enabled():
        raise LambdaUnavailable('lambda render disabled')
    try:
        from remotion_lambda import RemotionClient, RenderMediaParams, Privacy
    except ImportError as e:
        raise LambdaUnavailable('remotion-lambda not installed') from e
    c = conf()
    t0 = time.monotonic()
    key = hashlib.sha256((output_path + str(time.time())).encode()).hexdigest()[:16]
    bucket = _bucket()
    asset_keys = []
    try:
        remote_files = upload_assets(files, key, asset_keys)
    except Exception:
        _cleanup(bucket, asset_keys)
        raise
    client = RemotionClient(region=c.get('region') or 'us-east-1', serve_url=c['serve_url'], function_name=c['function_name'],
                            access_key=core.secret('REMOTION_AWS_ACCESS_KEY_ID'), secret_key=core.secret('REMOTION_AWS_SECRET_ACCESS_KEY'))
    assets = {'clipFrames': (props.get('assets') or {}).get('clipFrames') or None, 'photos': remote_files.get('photos') or {}, 'clip': remote_files.get('clip')}
    input_props = dict(props, assets=assets)
    params = RenderMediaParams(composition='RachelMotion', privacy=Privacy.PRIVATE, codec='h264', bucket_name=bucket,
                               frames_per_lambda=int(c.get('frames_per_lambda') or 60), muted=True, x264_preset='veryfast', crf=20,
                               image_format='jpeg', jpeg_quality=92, timeout_in_milliseconds=90000, max_retries=1,
                               delete_after=c.get('delete_after') or '1-day', input_props=input_props)
    res = client.render_media_on_lambda(params)
    cap = float(c.get('max_usd_per_render') or 0.05)
    out_key = None
    cost = 0.0
    try:
        while True:
            if time.monotonic() - t0 > timeout_s:
                raise RuntimeError('lambda render timed out after %ds' % timeout_s)
            time.sleep(2)
            pr = client.get_render_progress(render_id=res.render_id, bucket_name=res.bucket_name)
            if pr is None:
                continue
            costs = getattr(pr, 'costs', None)
            cost = float((costs.get('accruedSoFar') if isinstance(costs, dict) else getattr(costs, 'accrued_so_far', 0)) or 0)
            if cost > cap:
                raise RuntimeError('lambda render cost $%.3f exceeded cap $%.3f' % (cost, cap))
            if getattr(pr, 'fatalErrorEncountered', False):
                raise RuntimeError('lambda render failed: %s' % str(getattr(pr, 'errors', ''))[:300])
            if getattr(pr, 'done', False):
                out_key = getattr(pr, 'outKey', None)
                break
        if not out_key:
            raise RuntimeError('lambda render finished without outKey')
        tmp = output_path + '.lambda.part'
        _s3().download_file(res.bucket_name, out_key, tmp)
        if os.path.getsize(tmp) < 10000:
            raise RuntimeError('lambda output too small')
        os.replace(tmp, output_path)
    finally:
        _cleanup(res.bucket_name, asset_keys + [out_key])
        core.add_spend('paid', output_path, 'aws/remotion-lambda', cost)
    secs = round(time.monotonic() - t0, 1)
    frames = sum(max(30, int(round(float(b.get('frames') or 90)))) for b in props.get('beats') or [])
    return {'ok': True, 'engine': 'lambda', 'cost_usd': cost, 'secs': secs, 'frames': frames, 'render_id': res.render_id}
