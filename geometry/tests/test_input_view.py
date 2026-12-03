import base64
import io

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from forgespec_geo.server import app


def test_valid_flat_flange_is_not_a_raised_hub():
    # Independent front elevation: a 90 x 12 base with a 45 x 30 raised hub.
    target = Image.new('RGBA', (240, 130))
    draw = ImageDraw.Draw(target)
    draw.rectangle((24, 86, 204, 110), fill='navy')
    draw.rectangle((69, 26, 159, 86), fill='navy')
    png = io.BytesIO()
    target.save(png, 'PNG')
    client = TestClient(app)
    for height in (30, 0):
        params = dict(outer_diameter_mm=90, thickness_mm=12, bore_diameter_mm=30, hole_count=6,
                      hole_size='M6', bolt_circle_diameter_mm=65, hub_diameter_mm=45, hub_height_mm=height)
        design = dict(name='hub', assembly=dict(id='asm', name='assembly', instances=[dict(id='p', partId='p', qty=1)], mates=[]),
                      parts=[dict(id='p', name='hub', kind='custom', family='flange', material='steel',
                                  params=[dict(name=k, value=v, source='user') for k, v in params.items()])])
        build = client.post('/build', json={'design': design}).json()
        assert build['ok'], build
        job = build['jobId']
        assert all(c['status'] == 'pass' for c in client.post('/check', json={'jobId': job}).json()['checks'])
        response = client.post(f'/jobs/{job}/input-view', json=dict(azimuth=-90, elevation=0, roll=0,
                               alpha_input=base64.b64encode(png.getvalue()).decode()))
        assert response.status_code == 200, response.text
        metrics = response.json()['silhouette']
        assert metrics['iou'] > 0.95 if height else metrics['iou'] < 0.5
