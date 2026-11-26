"""Check the acceptance fixture and geometry measurement independently of CAD."""
from collections import Counter
import importlib.util
import io
from pathlib import Path
import re
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('verify_slicer', Path(__file__).parents[1] / 'verify-slicer.py')
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class AcceptanceGeometryTests(unittest.TestCase):
    def test_generated_cantilever_is_closed_and_consistently_wound(self):
        with tempfile.TemporaryDirectory() as directory:
            model = Path(directory) / 'probe.stl'
            self.assertEqual(verify.write_cantilever(model), [24, 12, 14])
            self.assertEqual(verify.stl_dimensions(model), [24, 12, 14])
            points = [tuple(map(float, values)) for values in re.findall(
                r'vertex\s+([\d.eE+-]+)\s+([\d.eE+-]+)\s+([\d.eE+-]+)', model.read_text())]
        edges, volume = Counter(), 0
        for offset in range(0, len(points), 3):
            a, b, c = points[offset:offset + 3]
            edges.update(((a, b), (b, c), (c, a)))
            volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                       + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        self.assertTrue(all(count == 1 and edges[(b, a)] == 1 for (a, b), count in edges.items()))
        self.assertAlmostEqual(volume, (6 * 10 + 24 * 4) * 12)

    def test_archive_bounds_apply_nested_component_and_build_transform(self):
        root = '''<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
            xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" unit="millimeter">
            <resources><object id="1"><components><component objectid="2" p:path="/3D/Objects/part.model"
            transform="1 0 0 0 1 0 0 0 1 3 4 5"/></components></object></resources>
            <build><item objectid="1" transform="0 1 0 -1 0 0 0 0 1 100 100 0"/></build></model>'''
        part = '''<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" unit="millimeter">
            <resources><object id="2"><mesh><vertices><vertex x="0" y="0" z="0"/>
            <vertex x="24" y="12" z="14"/></vertices></mesh></object></resources></model>'''
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as archive:
            archive.writestr('3D/3dmodel.model', root)
            archive.writestr('3D/Objects/part.model', part)
        with zipfile.ZipFile(data) as archive:
            self.assertEqual(verify.archive_dimensions(archive), [12, 24, 14])


if __name__ == '__main__':
    unittest.main()
