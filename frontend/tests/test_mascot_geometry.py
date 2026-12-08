"""Regression tests for the shared paper-mascot geometry and drawing."""

import math
import unittest

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from main import MascotWidget


class MascotGeometryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.mascot = MascotWidget(mini=False)

    def tearDown(self):
        self.mascot.close()
        self.mascot.deleteLater()
        self.app.processEvents()

    def test_fit_rect_is_square_and_centered_for_wide_sidebar(self):
        bounds = QRectF(8, 3, 420, 145)
        fitted = self.mascot.fit_mascot_rect(bounds, scale=0.94)

        self.assertAlmostEqual(fitted.width(), fitted.height(), places=6)
        self.assertAlmostEqual(fitted.center().x(), bounds.center().x(), places=6)
        self.assertAlmostEqual(fitted.center().y(), bounds.center().y(), places=6)
        self.assertLessEqual(fitted.width(), bounds.height())

    def test_all_moods_share_one_stable_body_outline(self):
        rect = QRectF(20, 10, 160, 160)
        outlines = []
        for mood in ("calm", "normal", "happy", "excited"):
            self.mascot.set_emotion(mood)
            outlines.append([
                (round(point.x(), 5), round(point.y(), 5))
                for point in self.mascot.get_paper_points(rect)
            ])

        self.assertTrue(all(outline == outlines[0] for outline in outlines[1:]))

    def test_outline_stays_inside_its_square_viewport(self):
        rect = QRectF(10, 10, 140, 140)
        path = self.mascot.get_paper_path(rect)
        bounds = path.boundingRect()

        self.assertGreater(bounds.width(), rect.width() * 0.85)
        self.assertGreater(bounds.height(), rect.height() * 0.85)
        # The restored paper outline intentionally has uneven, soft corners;
        # allow the original 7%-wide side inset and slightly shorter lower edge.
        self.assertLessEqual(bounds.left(), rect.left() + rect.width() * 0.08)
        self.assertGreaterEqual(bounds.right(), rect.right() - rect.width() * 0.08)
        self.assertLessEqual(bounds.top(), rect.top() + rect.height() * 0.08)
        self.assertGreaterEqual(bounds.bottom(), rect.bottom() - rect.height() * 0.08)

    def test_outline_keeps_original_crumpled_paper_character(self):
        rect = QRectF(10, 10, 160, 160)
        points = self.mascot.get_paper_points(rect)
        normalized = [
            ((point.x() - rect.x()) / rect.width(),
             (point.y() - rect.y()) / rect.height())
            for point in points
        ]
        radii = [math.hypot(x - 0.5, y - 0.5) for x, y in normalized]

        # A circle has nearly constant center-to-edge radii. The mascot's
        # original folded-paper silhouette must retain clear asymmetry/notches.
        self.assertEqual(len(points), 14)
        self.assertGreater(max(radii) - min(radii), 0.12)

    def test_every_mood_renders_without_an_empty_image(self):
        rect = QRectF(12, 12, 176, 176)
        for mood in ("calm", "normal", "happy", "excited"):
            with self.subTest(mood=mood):
                self.mascot.set_emotion(mood)
                image = QImage(200, 200, QImage.Format.Format_ARGB32_Premultiplied)
                image.fill(QColor("transparent"))
                painter = QPainter(image)
                self.mascot.draw_mascot(painter, rect)
                painter.end()
                self.assertFalse(image.isNull())
                self.assertNotEqual(image.pixelColor(100, 100), QColor("transparent"))


if __name__ == "__main__":
    unittest.main()
