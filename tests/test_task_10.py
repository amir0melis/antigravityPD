from unittest.mock import AsyncMock, patch
from services.academic_service import get_student_points
import unittest
from services.academic_service import calculate_points
from services.academic_service import update_points
from services.academic_service import get_academic_summary

class TestAcademicService(unittest.TestCase):

    def test_calculate_points(self):
        result = calculate_points(42, 60)
        self.assertEqual(result["missing"], 18)

    def test_exceeded_points(self):
        result = calculate_points(80, 60)
        self.assertEqual(result["missing"], 0)

    def test_equal_points(self):
        result = calculate_points(60, 60)
        self.assertEqual(result["missing"], 0)

    def test_negative_points(self):
        with self.assertRaises(ValueError):
            calculate_points(-10, 60)


class TestAsyncAcademicService(unittest.IsolatedAsyncioTestCase):

    async def test_get_student_points(self):
        data = [
            {
                "subject": "Математика",
                "current_points": 42,
                "required_points": 60,
                "max_points": 100
            }
        ]

        with patch(
            "database.repository.get_points",
            new_callable=AsyncMock,
            create=True
        ) as mock_get_points:

            mock_get_points.return_value = data

            result = await get_student_points(123)

            self.assertEqual(result, data)
            mock_get_points.assert_awaited_once_with(123)

    async def test_update_points(self):
        with patch(
            "database.repository.save_points",
            new_callable=AsyncMock,
            create=True
        ) as mock_save_points:

            await update_points(123, "Математика", 42, 60, 100)

            mock_save_points.assert_awaited_once_with(
                123, "Математика", 42, 60, 100
            )

    async def test_update_invalid_points(self):
        with self.assertRaises(ValueError):
            await update_points(123, "Математика", 120, 60, 100)

    async def test_academic_summary(self):
        data = [
            {
                "subject": "Математика",
                "current_points": 42,
                "required_points": 60,
                "max_points": 100
            },
            {
                "subject": "Программирование",
                "current_points": 80,
                "required_points": 60,
                "max_points": 100
            }
        ]

        with patch(
            "database.repository.get_points",
            new_callable=AsyncMock,
            create=True
        ) as mock_get_points:

            mock_get_points.return_value = data

            result = await get_academic_summary(123)

            self.assertEqual(result["total_subjects"], 2)
            self.assertEqual(result["total_points"], 122)
            self.assertEqual(result["total_maximum"], 200)
            self.assertEqual(result["completed_subjects"], 1)
            self.assertEqual(result["progress"], 61.0)