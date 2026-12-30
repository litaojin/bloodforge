"""Bounded native-video regression for a reopened Blender folded quad."""
import json
import subprocess
import unittest

import test_blend_video
from test_blend_video import FFMPEG, FIXTURES


class FoldedQuadVideoTests(unittest.TestCase):
    setUp = test_blend_video.BlendVideoTests.setUp
    run_video = test_blend_video.BlendVideoTests.run_video

    @unittest.skipUnless(FFMPEG, 'requires independent MP4 encoding and decoding tools')
    def test_folded_quad_retains_face_and_depth_winner(self):
        oracle=json.loads((FIXTURES/'video-folded-quad-oracle.json').read_text())
        w,h=oracle['width'],oracle['height']
        r=self.run_video('quad',prefix='video-folded',mode='--color')
        self.assertEqual(r.returncode,0,r.stderr)
        frame=subprocess.check_output([FFMPEG,'-v','error','-threads','1','-i',self.output,
                                       '-threads','1','-f','rawvideo','-pix_fmt','rgb24','-'])
        self.assertEqual(len(frame),w*h*3)
        for name,points in oracle['witnesses'].items():
            for x,y in points:
                at=3*(y*w+x); red,green,blue=frame[at:at+3]
                if name=='Folded Quad':
                    self.assertGreater(blue-max(red,green),90,(name,x,y,red,green,blue))
                else:
                    self.assertGreater(red-max(green,blue),90,(name,x,y,red,green,blue))
