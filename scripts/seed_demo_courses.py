"""Idempotent, production-safe demo courses & sections seeder for ELIO LMS.

Designed to populate realistic courses, multiple sections (OPEN / DRAFT / ARCHIVED),
topics, materials (TEXT & LINK), assignments (INDIVIDUAL & GROUP), published quizzes
(with frozen snapshot questions), and announcements without touching user accounts
or embedding credentials.

Usage (inside backend repo or container /app):
    python -m scripts.seed_demo_courses --list-users
    python -m scripts.seed_demo_courses --dry-run --enroll-all-students
    python -m scripts.seed_demo_courses --instructor-email prof@example.com --enroll-all-students

Or piped directly into the running production API container on elio-vm:
    docker compose --env-file .env -f docker-compose.prod.yml exec -T api \
        python - --enroll-all-students < seed_demo_courses.py
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

if "" not in sys.path and os.getcwd() not in sys.path:
    sys.path.insert(0, os.getcwd())

from app.core.config import Settings  # noqa: E402
from app.domain.entities import CourseRole  # noqa: E402
from app.infrastructure.db.connection import MySQLDatabase  # noqa: E402
from app.infrastructure.db.repositories.assessment_repository import (  # noqa: E402
    AssessmentRepository,
)
from app.infrastructure.db.repositories.content_repository import ContentRepository  # noqa: E402
from app.infrastructure.db.repositories.course_repository import CourseRepository  # noqa: E402
from app.infrastructure.db.repositories.notification_repository import (  # noqa: E402
    NotificationRepository,
)
from app.infrastructure.db.repositories.quiz_repository import QuizRepository  # noqa: E402
from app.infrastructure.db.sql import Sql  # noqa: E402


@dataclass(frozen=True)
class MaterialSpec:
    title: str
    kind: str  # "TEXT" | "LINK"
    body: str = ""
    external_url: str = ""
    status: str = "PUBLISHED"
    mandatory: bool = True


@dataclass(frozen=True)
class TopicSpec:
    title: str
    materials: tuple[MaterialSpec, ...] = ()


@dataclass(frozen=True)
class AssignmentSpec:
    topic_title: str
    title: str
    instructions: str
    mode: str = "INDIVIDUAL"  # "INDIVIDUAL" | "GROUP"
    min_group_size: int | None = None
    max_group_size: int | None = None
    max_score: Decimal = Decimal("10.00")
    weight: Decimal = Decimal("20.00")
    mandatory: bool = True
    status: str = "PUBLISHED"
    open_offset_days: int = -2
    due_offset_days: int = 10
    cutoff_offset_days: int = 12


@dataclass(frozen=True)
class QuestionSpec:
    qtype: str  # "SINGLE_CHOICE" | "TRUE_FALSE"
    text: str
    options: tuple[str, ...] = ()
    correct_option: int | None = None  # 1-based for SINGLE_CHOICE
    correct_answer: bool | None = None  # bool for TRUE_FALSE
    explanation: str = ""


@dataclass(frozen=True)
class QuizSpec:
    topic_title: str
    title: str
    duration_minutes: int = 20
    max_attempts: int = 2
    grading_method: str = "HIGHEST_SCORE"
    release_policy: str = "IMMEDIATE"
    total_points: Decimal = Decimal("10.00")
    weight: Decimal = Decimal("15.00")
    mandatory: bool = True
    open_offset_days: int = -1
    close_offset_days: int = 21
    questions: tuple[QuestionSpec, ...] = ()


@dataclass(frozen=True)
class AnnouncementSpec:
    title: str
    body: str


@dataclass(frozen=True)
class OfferingSpec:
    semester: str
    section_code: str
    title: str
    state: str = "OPEN"  # "OPEN" | "DRAFT" | "ARCHIVED"
    join_code: str | None = None
    join_code_enabled: bool = False
    learning_information: str = ""
    topics: tuple[TopicSpec, ...] = ()
    assignments: tuple[AssignmentSpec, ...] = ()
    quizzes: tuple[QuizSpec, ...] = ()
    announcements: tuple[AnnouncementSpec, ...] = ()


@dataclass(frozen=True)
class CourseSpec:
    course_code: str
    course_name: str
    credits: Decimal
    description: str
    offerings: tuple[OfferingSpec, ...] = field(default_factory=tuple)


def _sc(
    text: str,
    options: tuple[str, str, str, str],
    correct_option: int,
    explanation: str,
) -> QuestionSpec:
    return QuestionSpec(
        qtype="SINGLE_CHOICE",
        text=text,
        options=options,
        correct_option=correct_option,
        explanation=explanation,
    )


def _tf(text: str, correct_answer: bool, explanation: str) -> QuestionSpec:
    return QuestionSpec(
        qtype="TRUE_FALSE",
        text=text,
        correct_answer=correct_answer,
        explanation=explanation,
    )


def _topic_materials(
    summary_title: str,
    summary_body: str,
    ref_title: str,
    ref_url: str,
    *,
    status: str = "PUBLISHED",
) -> tuple[MaterialSpec, MaterialSpec]:
    return (
        MaterialSpec(
            title=summary_title,
            kind="TEXT",
            body=summary_body,
            status=status,
            mandatory=True,
        ),
        MaterialSpec(
            title=ref_title,
            kind="LINK",
            external_url=ref_url,
            status=status,
            mandatory=False,
        ),
    )


DEMO_COURSES: tuple[CourseSpec, ...] = (
    # 1. CO2003 — Cấu trúc Dữ liệu và Giải thuật
    CourseSpec(
        course_code="CO2003",
        course_name="Cấu trúc Dữ liệu và Giải thuật",
        credits=Decimal("4.0"),
        description=(
            "Môn học trang bị kiến thức nền tảng về phân tích độ phức tạp giải thuật, "
            "cấu trúc dữ liệu tuyến tính, cây tìm kiếm cân bằng (AVL), heap, bảng băm, "
            "thuật toán sắp xếp và đồ thị."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Cấu trúc Dữ liệu và Giải thuật · L01",
                state="OPEN",
                join_code="DSA261",
                join_code_enabled=True,
                learning_information=(
                    "Lịch học: Thứ 2 (Tiết 1–3) & Thực hành Thứ 5. "
                    "Đánh giá: Quiz (20%), BTL 1 (20%), BTL 2 nhóm (20%), Thi cuối kỳ (40%)."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 0–2: Giới thiệu & Độ phức tạp giải thuật",
                        materials=_topic_materials(
                            "Tóm tắt bài giảng Chương 0–2: Big-O, Omega, Theta",
                            "Nội dung trọng tâm: mô hình RAM, đếm số phép toán sơ cấp, ký hiệu tiệm cận "
                            "O(1), O(log n), O(n), O(n log n), O(n^2) và cách đánh giá vòng lặp lồng nhau.",
                            "Tài liệu tham khảo Big-O Cheat Sheet",
                            "https://www.bigocheatsheet.com/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3–4: Đệ quy & Danh sách tuyến tính (Lists)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3–4: Đệ quy, ArrayList & LinkedList",
                            "So sánh ArrayList và Singly/Doubly LinkedList về truy cập ngẫu nhiên O(1) vs O(n), "
                            "chèn/xóa tại đầu hoặc giữa danh sách, và tối ưu đệ quy đuôi.",
                            "Visualgo — Linked List Visualization",
                            "https://visualgo.net/en/list",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 5: Ngăn xếp và Hàng đợi (Stacks & Queues)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 5: Stack (LIFO) & Queue (FIFO)",
                            "Cài đặt Stack và Queue bằng mảng vòng và danh sách liên kết. "
                            "Ứng dụng: chuyển biểu thức trung tố sang hậu tố, duyệt BFS, quản lý call stack.",
                            "Visualgo — Stack & Queue",
                            "https://visualgo.net/en/list",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 6–7: Cây nhị phân & Cây cân bằng AVL",
                        materials=_topic_materials(
                            "Tóm tắt Chương 6–7: BST và phép xoay cân bằng AVL",
                            "Duyệt cây Pre-order, In-order, Post-order, Level-order. "
                            "Hệ số cân bằng (Balance Factor in {-1, 0, 1}) và 4 phép xoay LL, RR, LR, RL trên cây AVL.",
                            "Visualgo — AVL & Binary Search Tree",
                            "https://visualgo.net/en/bst",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 8–9: Heap, Hàng đợi ưu tiên & Bảng băm",
                        materials=_topic_materials(
                            "Tóm tắt Chương 8–9: Binary Heap & Hash Table",
                            "Xây dựng Heap O(n) bằng bottom-up heapify, HeapSort O(n log n). "
                            "Bảng băm: hàm băm, xử lý đụng độ bằng Separate Chaining và Open Addressing.",
                            "Visualgo — Binary Heap & Hash Table",
                            "https://visualgo.net/en/heap",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 10–11: Sắp xếp & Đồ thị (Sorting & Graphs)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 10–11: QuickSort, MergeSort, BFS, DFS, Dijkstra",
                            "Phân tích QuickSort, MergeSort, TimSort. Biểu diễn đồ thị bằng danh sách kề, "
                            "duyệt BFS/DFS, sắp xếp Topo và thuật toán đường đi ngắn nhất Dijkstra.",
                            "Visualgo — Graph Traversal & Shortest Paths",
                            "https://visualgo.net/en/dfsbfs",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 3–4: Đệ quy & Danh sách tuyến tính (Lists)",
                        title="BTL 1: Quản lý danh sách & Đệ quy",
                        instructions=(
                            "Cài đặt cấu trúc dữ liệu danh sách liên kết kép và bộ phân tích biểu thức đệ quy "
                            "bằng C++/Python. Nộp mã nguồn nén .zip kèm báo cáo phân tích độ phức tạp."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("20.00"),
                        open_offset_days=-3,
                        due_offset_days=9,
                        cutoff_offset_days=11,
                    ),
                    AssignmentSpec(
                        topic_title="Chương 6–7: Cây nhị phân & Cây cân bằng AVL",
                        title="BTL 2: Cây AVL, Heap và Đồ thị",
                        instructions=(
                            "Làm việc theo nhóm 2–3 sinh viên. Xây dựng chỉ mục tìm kiếm dùng cây AVL, "
                            "hàng đợi ưu tiên Max-Heap và module tìm đường đi ngắn nhất trên đồ thị có hướng."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=3,
                        weight=Decimal("20.00"),
                        open_offset_days=-1,
                        due_offset_days=21,
                        cutoff_offset_days=24,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 0–2: Giới thiệu & Độ phức tạp giải thuật",
                        title="Kiểm tra nhanh Chương 1–4: Độ phức tạp & Danh sách",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Độ phức tạp thời gian trung bình của thao tác tìm kiếm nhị phân (Binary Search) trên mảng đã sắp xếp kích thước n là gì?",
                                ("O(1)", "O(log n)", "O(n)", "O(n log n)"),
                                2,
                                "Mỗi bước tìm kiếm nhị phân giảm không gian tìm kiếm đi một nửa, nên tốn O(log n).",
                            ),
                            _sc(
                                "Thao tác chèn một phần tử vào đầu danh sách liên kết đơn (khi có con trỏ head) có độ phức tạp nào?",
                                ("O(1)", "O(log n)", "O(n)", "O(n^2)"),
                                1,
                                "Chỉ cần cập nhật next của node mới và trỏ head về node mới trong thời gian hằng số O(1).",
                            ),
                            _tf(
                                "Truy cập phần tử tại chỉ số i bất kỳ trong Singly LinkedList tốn thời gian O(1).",
                                False,
                                "Danh sách liên kết đơn phải duyệt tuần tự từ head nên tốn O(n) trong trường hợp tổng quát.",
                            ),
                            _sc(
                                "Hàm đệ quy tính Fibonacci ngây thơ F(n) = F(n-1) + F(n-2) có độ phức tạp thời gian là:",
                                ("O(n)", "O(n log n)", "O(2^n)", "O(log n)"),
                                3,
                                "Cây gọi đệ quy phân nhánh nhị phân với độ sâu n nên số lời gọi hàm tăng theo hàm mũ O(2^n).",
                            ),
                            _tf(
                                "Ngăn xếp (Stack) hoạt động theo nguyên tắc LIFO (Last-In, First-Out).",
                                True,
                                "Phần tử được đẩy vào sau cùng sẽ được lấy ra đầu tiên.",
                            ),
                        ),
                    ),
                    QuizSpec(
                        topic_title="Chương 6–7: Cây nhị phân & Cây cân bằng AVL",
                        title="Kiểm tra giữa kỳ: Cây AVL, Heap & Bảng băm",
                        duration_minutes=25,
                        release_policy="AFTER_CLOSE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Chiều cao tối đa của cây AVL chứa n nút luôn bị chặn trên bởi:",
                                ("O(log n)", "O(sqrt(n))", "O(n)", "O(n log n)"),
                                1,
                                "Nhờ bất biến cân bằng |h(left) - h(right)| <= 1, chiều cao cây AVL luôn là O(log n).",
                            ),
                            _sc(
                                "Phép duyệt cây nhị phân tìm kiếm (BST) nào cho kết quả là dãy khóa tăng dần?",
                                ("Pre-order", "In-order", "Post-order", "Level-order"),
                                2,
                                "Duyệt In-order (Trái -> Gốc -> Phải) trên BST luôn trả về thứ tự không giảm.",
                            ),
                            _sc(
                                "Độ phức tạp của thuật toán xây dựng Binary Heap (bottom-up heapify) từ mảng n phần tử là:",
                                ("O(log n)", "O(n)", "O(n log n)", "O(n^2)"),
                                2,
                                "Tổng chi phí sift-down trên các tầng dưới lên hội tụ về O(n).",
                            ),
                            _tf(
                                "Trong Max-Heap, phần tử nhỏ nhất luôn nằm ở nút gốc.",
                                False,
                                "Trong Max-Heap, phần tử lớn nhất nằm ở nút gốc; phần tử nhỏ nhất nằm ở một nút lá.",
                            ),
                            _sc(
                                "Kỹ thuật xử lý đụng độ trong bảng băm bằng cách lưu danh sách liên kết tại mỗi bucket gọi là:",
                                (
                                    "Linear Probing",
                                    "Quadratic Probing",
                                    "Separate Chaining",
                                    "Double Hashing",
                                ),
                                3,
                                "Separate Chaining dùng cấu trúc dữ liệu phụ (thường là linked list) tại mỗi ô bảng băm.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Chào mừng đến lớp Cấu trúc Dữ liệu & Giải thuật (HK261)",
                        body=(
                            "Các bạn sinh viên đọc kỹ tài liệu Chương 0–2 và hoàn thành bài Quiz nhanh "
                            "trước cuối tuần. BTL 1 đã mở trên hệ thống."
                        ),
                    ),
                    AnnouncementSpec(
                        title="Hướng dẫn đăng ký nhóm BTL 2 (Cây AVL & Đồ thị)",
                        body=(
                            "Mỗi nhóm gồm 2–3 thành viên cùng lớp L01. Sinh viên tự tạo hoặc tham gia nhóm "
                            "trực tiếp trong mục Bài tập lớn 2 trên ELIO trước hạn chót."
                        ),
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK261",
                section_code="L02",
                title="Cấu trúc Dữ liệu và Giải thuật · L02",
                state="OPEN",
                join_code="DSA262",
                join_code_enabled=True,
                learning_information=(
                    "Lớp L02 học vào Thứ 4 (Tiết 7–9). Mã tham gia nhanh: DSA262."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 0–2: Phân tích thuật toán & Ký hiệu tiệm cận",
                        materials=_topic_materials(
                            "Slide tóm tắt Chương 0–2 (L02)",
                            "Ôn tập độ phức tạp thời gian, không gian và quy tắc cộng/nhân trong phân tích thuật toán.",
                            "CLRS Reference Notes",
                            "https://visualgo.net/en",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3–5: Đệ quy, Lists, Stack & Queue",
                        materials=_topic_materials(
                            "Bài đọc Chương 3–5: Cấu trúc dữ liệu tuyến tính",
                            "Thực hành cài đặt danh sách liên kết, ngăn xếp và hàng đợi vòng.",
                            "Visualgo — Lists & Queues",
                            "https://visualgo.net/en/list",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 6–8: Cây BST, AVL và Binary Heap",
                        materials=_topic_materials(
                            "Ghi chú cây cân bằng AVL & Heap",
                            "Tổng hợp các trường hợp mất cân bằng LL, RR, LR, RL và thao tác extract-max.",
                            "Visualgo — BST & AVL",
                            "https://visualgo.net/en/bst",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 9–11: Hash Table, Sorting & Graph",
                        materials=_topic_materials(
                            "Tổng hợp Sắp xếp & Đồ thị",
                            "So sánh QuickSort, MergeSort và thuật toán duyệt đồ thị BFS/DFS.",
                            "Visualgo — Sorting",
                            "https://visualgo.net/en/sorting",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 3–5: Đệ quy, Lists, Stack & Queue",
                        title="Bài tập thực hành 1 (L02): LinkedList & Stack",
                        instructions="Cài đặt danh sách liên kết và bộ kiểm tra ngoặc hợp lệ bằng Stack.",
                        mode="INDIVIDUAL",
                        weight=Decimal("25.00"),
                        open_offset_days=-2,
                        due_offset_days=12,
                        cutoff_offset_days=14,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 0–2: Phân tích thuật toán & Ký hiệu tiệm cận",
                        title="Quiz 1 (L02): Độ phức tạp & Cấu trúc tuyến tính",
                        duration_minutes=15,
                        release_policy="IMMEDIATE",
                        weight=Decimal("15.00"),
                        questions=(
                            _sc(
                                "Sắp xếp trộn (Merge Sort) có độ phức tạp trường hợp xấu nhất là:",
                                ("O(n)", "O(n log n)", "O(n^2)", "O(log n)"),
                                2,
                                "Merge Sort chia đôi mảng và trộn tuyến tính ở mỗi mức nên luôn là O(n log n).",
                            ),
                            _tf(
                                "Hàng đợi (Queue) cho phép thêm phần tử ở một đầu và lấy phần tử ở đầu còn lại (FIFO).",
                                True,
                                "Queue hoạt động theo nguyên tắc First-In, First-Out.",
                            ),
                            _sc(
                                "Trong trường hợp xấu nhất khi mọi khóa va chạm vào cùng một bucket (Separate Chaining), thao tác tìm kiếm mất:",
                                ("O(1)", "O(log n)", "O(n)", "O(n log n)"),
                                3,
                                "Phải duyệt toàn bộ danh sách liên kết dài n tại bucket đó.",
                            ),
                            _tf(
                                "QuickSort luôn có độ phức tạp O(n log n) ngay cả khi mảng đã sắp xếp và chọn pivot ở đầu mảng.",
                                False,
                                "Nếu chọn pivot không tốt trên mảng đã sắp xếp, QuickSort suy biến thành O(n^2).",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Lịch học và tài liệu lớp CO2003 - L02",
                        body="Lớp L02 dùng chung bộ slide với L01. Các bạn theo dõi hạn nộp Bài tập thực hành 1.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK251",
                section_code="L01",
                title="Cấu trúc Dữ liệu và Giải thuật · HK251 (Lưu trữ)",
                state="ARCHIVED",
                join_code="DSA251",
                join_code_enabled=False,
                learning_information="Lớp học kỳ 251 đã kết thúc và lưu trữ để tham khảo tài liệu.",
                topics=(
                    TopicSpec(
                        title="Tài liệu lưu trữ HK251 — Chương 1–5",
                        materials=_topic_materials(
                            "Đề cương & Slide HK251 (Phần 1)",
                            "Bộ bài giảng cấu trúc dữ liệu tuyến tính học kỳ 251.",
                            "Visualgo Archive",
                            "https://visualgo.net/en",
                        ),
                    ),
                    TopicSpec(
                        title="Tài liệu lưu trữ HK251 — Chương 6–11",
                        materials=_topic_materials(
                            "Đề cương & Slide HK251 (Phần 2)",
                            "Bộ bài giảng cây, heap, bảng băm và đồ thị học kỳ 251.",
                            "Big-O Reference",
                            "https://www.bigocheatsheet.com/",
                        ),
                    ),
                    TopicSpec(
                        title="Đề thi mẫu các năm trước",
                        materials=_topic_materials(
                            "Tổng hợp đề ôn tập cuối kỳ DSA",
                            "Bao gồm câu hỏi trắc nghiệm cây AVL, bảng băm và thuật toán trên đồ thị.",
                            "CP-Algorithms",
                            "https://cp-algorithms.com/",
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Lưu trữ lớp học kỳ HK251",
                        body="Lớp học phần HK251 đã hoàn tất tổng kết điểm và chuyển sang trạng thái lưu trữ.",
                    ),
                ),
            ),
        ),
    ),
    # 2. CO2007 — Kiến trúc Máy tính
    CourseSpec(
        course_code="CO2007",
        course_name="Kiến trúc Máy tính",
        credits=Decimal("4.0"),
        description=(
            "Nghiên cứu tổ chức và kiến trúc máy tính hiện đại theo giáo trình Patterson & Hennessy: "
            "đánh giá hiệu năng CPU, tập lệnh MIPS/RISC-V, số học máy tính, datapath, pipeline và bộ nhớ cache."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Kiến trúc Máy tính · L01",
                state="OPEN",
                join_code="COA261",
                join_code_enabled=True,
                learning_information=(
                    "Tài liệu chính: Computer Organization and Design (5th Ed). "
                    "Thực hành mô phỏng hợp ngữ bằng MARS / RARS."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 1: Khái niệm máy tính & Hiệu năng (Performance)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1: Công thức CPU Time, CPI & Luật Amdahl",
                            "CPU Execution Time = IC * CPI * Clock Cycle Time. "
                            "Phân tích mức tiêu thụ năng lượng (Power Wall) và chuyển dịch sang kiến trúc đa nhân.",
                            "RISC-V & Computer Architecture Portal",
                            "https://riscv.org/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 2: Kiến trúc tập lệnh MIPS / RISC-V",
                        materials=_topic_materials(
                            "Tóm tắt Chương 2: Thanh ghi, Định dạng lệnh R/I/J & Gọi hàm",
                            "32 thanh ghi MIPS, quy ước $a0-$a3, $v0-$v1, $t0-$t9, $s0-$s7, $sp, $ra. "
                            "Biểu diễn lệnh máy 32-bit và cơ chế lưu trữ Big/Little Endian.",
                            "MARS MIPS Simulator",
                            "https://courses.missouristate.edu/KenVollmar/MARS/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Số học máy tính & Biểu diễn dấu phẩy động",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Số bù 2, ALU & Chuẩn IEEE 754",
                            "Phép cộng/trừ bù 2, phát hiện tràn số (Overflow). "
                            "Bộ nhân/chia nhị phân và chuẩn số thực dấu phẩy động IEEE 754 single/double precision.",
                            "IEEE 754 Floating-Point Converter",
                            "https://www.h-schmidt.net/FloatConverter/IEEE754.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4: Bộ xử lý Đơn chu kỳ & Pipeline",
                        materials=_topic_materials(
                            "Tóm tắt Chương 4: Datapath, Control Unit & Hazard trong Pipeline",
                            "5 tầng pipeline: IF, ID, EX, MEM, WB. "
                            "Xử lý Data Hazard (Forwarding, Stall) và Control Hazard (Branch Prediction).",
                            "Patterson & Hennessy Companion",
                            "https://www.elsevier.com/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 5: Hệ thống phân cấp bộ nhớ & Cache",
                        materials=_topic_materials(
                            "Tóm tắt Chương 5: Direct-Mapped, Set-Associative Cache & Virtual Memory",
                            "Nguyên lý cục bộ (Temporal & Spatial Locality), tính Tag/Index/Offset, "
                            "tỷ lệ Miss Rate, Write-Through vs Write-Back và TLB.",
                            "Memory Hierarchy Overview",
                            "https://en.wikipedia.org/wiki/CPU_cache",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 2: Kiến trúc tập lệnh MIPS / RISC-V",
                        title="Lab 1: Lập trình hợp ngữ MIPS",
                        instructions=(
                            "Viết các chương trình hợp ngữ MIPS chạy trên MARS: xử lý mảng số nguyên, "
                            "hàm đệ quy và thao tác chuỗi ký tự. Nộp file .asm kèm ảnh chụp kết quả chạy."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("15.00"),
                        open_offset_days=-2,
                        due_offset_days=8,
                        cutoff_offset_days=10,
                    ),
                    AssignmentSpec(
                        topic_title="Chương 4: Bộ xử lý Đơn chu kỳ & Pipeline",
                        title="Bài tập lớn: Mô phỏng Datapath & Pipeline",
                        instructions=(
                            "Thiết kế và mô phỏng bộ xử lý 5 tầng pipeline hỗ trợ forwarding cho tập lệnh con "
                            "MIPS (add, sub, lw, sw, beq). Nộp báo cáo phân tích hazard và file mô phỏng."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("25.00"),
                        open_offset_days=0,
                        due_offset_days=22,
                        cutoff_offset_days=25,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 1: Khái niệm máy tính & Hiệu năng (Performance)",
                        title="Quiz Chương 1–2: Hiệu năng CPU & Tập lệnh",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Theo công thức hiệu năng kinh điển, CPU Execution Time của một chương trình được tính bằng:",
                                (
                                    "Instruction Count × CPI × Clock Cycle Time",
                                    "Instruction Count / (CPI × Clock Rate)",
                                    "CPI × Clock Rate / Instruction Count",
                                    "Instruction Count + CPI + Clock Cycle Time",
                                ),
                                1,
                                "Thời gian thực thi CPU bằng tổng số lệnh nhân CPI trung bình nhân chu kỳ xung nhịp.",
                            ),
                            _sc(
                                "Trong kiến trúc MIPS 32-bit, lệnh `lw $t0, 8($s1)` thuộc định dạng lệnh nào?",
                                ("R-format", "I-format", "J-format", "S-format"),
                                2,
                                "Lệnh load word dùng hai thanh ghi và một hằng số offset 16-bit nên thuộc I-format.",
                            ),
                            _tf(
                                "Theo định luật Amdahl, việc tăng tốc một phần chiếm 50% thời gian chạy lên vô hạn lần giúp tổng tốc độ tăng gấp đôi.",
                                True,
                                "Speedup = 1 / ((1 - 0.5) + 0.5 / inf) = 1 / 0.5 = 2.",
                            ),
                            _sc(
                                "Trong chuẩn IEEE 754 single precision (32-bit), số bit dành cho phần mũ (exponent) là:",
                                ("7 bit", "8 bit", "11 bit", "23 bit"),
                                2,
                                "IEEE 754 32-bit gồm 1 bit dấu, 8 bit mũ (bias 127) và 23 bit phần định trị.",
                            ),
                            _tf(
                                "Forwarding (Bypassing) giúp giảm số chu kỳ chờ (stall) khi xảy ra phụ thuộc dữ liệu Read-After-Write.",
                                True,
                                "Forwarding truyền trực tiếp kết quả từ đầu ra tầng EX/MEM về đầu vào ALU.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Cài đặt phần mềm giả lập MARS cho môn Kiến trúc Máy tính",
                        body=(
                            "Sinh viên tải Java Runtime và MARS 4.5 để chuẩn bị cho buổi thực hành hợp ngữ MIPS tuần tới."
                        ),
                    ),
                    AnnouncementSpec(
                        title="Lưu ý về bài Quiz Chương 1–2",
                        body=(
                            "Bài Quiz gồm 5 câu hỏi (20 phút), cho phép tối đa 2 lượt làm bài và lấy điểm cao nhất."
                        ),
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK251",
                section_code="L02",
                title="Kiến trúc Máy tính · HK251 (Lưu trữ)",
                state="ARCHIVED",
                join_code="COA252",
                join_code_enabled=False,
                learning_information="Lớp Kiến trúc Máy tính HK251 — Đã hoàn thành.",
                topics=(
                    TopicSpec(
                        title="Lưu trữ Chương 1–2: Performance & MIPS",
                        materials=_topic_materials(
                            "Slide bài giảng Chương 1–2 (HK251)",
                            "Tổng hợp công thức hiệu năng và bảng mã lệnh MIPS.",
                            "MIPS Green Sheet Reference",
                            "https://inst.eecs.berkeley.edu/~cs61c/",
                        ),
                    ),
                    TopicSpec(
                        title="Lưu trữ Chương 3–4: ALU & Pipeline",
                        materials=_topic_materials(
                            "Slide bài giảng Chương 3–4 (HK251)",
                            "Thiết kế bộ cộng Carry-Lookahead và sơ đồ Pipeline 5 tầng.",
                            "RISC-V Instruction Set",
                            "https://riscv.org/",
                        ),
                    ),
                    TopicSpec(
                        title="Lưu trữ Chương 5: Cache & Bộ nhớ ảo",
                        materials=_topic_materials(
                            "Bài tập ôn tập Cache Mapping",
                            "Các bài tập tính Miss Rate và kích thước bảng trang (Page Table).",
                            "Cache Architecture Guide",
                            "https://en.wikipedia.org/wiki/CPU_cache",
                        ),
                    ),
                ),
            ),
        ),
    ),
    # 3. CO2013 — Hệ Cơ sở Dữ liệu
    CourseSpec(
        course_code="CO2013",
        course_name="Hệ Cơ sở Dữ liệu",
        credits=Decimal("4.0"),
        description=(
            "Thiết kế và cài đặt cơ sở dữ liệu quan hệ: mô hình ERD/EERD, đại số quan hệ, "
            "SQL (DDL, DML, View, Trigger, Stored Procedure), chuẩn hóa lược đồ và quản lý giao tác."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Hệ Cơ sở Dữ liệu · L01",
                state="OPEN",
                join_code="DBS261",
                join_code_enabled=True,
                learning_information=(
                    "Hệ quản trị CSDL thực hành: MySQL 8.4. "
                    "BTL thiết kế hệ thống quản lý học tập / thương mại theo nhóm 3–4 người."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 1–2: Mô hình Thực thể - Kết hợp (ERD & EERD)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1–2: Thực thể yếu, Bản số & EERD",
                            "Phân biệt thực thể mạnh/yếu, thuộc tính đa trị, kế thừa ISA (Disjoint/Overlapping) "
                            "và quy tắc chuyển đổi sang lược đồ quan hệ.",
                            "Draw.io ERD Modeling",
                            "https://app.diagrams.net/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Mô hình dữ liệu quan hệ & Đại số quan hệ",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Phép chọn, Chiếu, Kết nối & Phép chia",
                            "Các phép toán đại số quan hệ cơ bản và mở rộng: Sigma, Pi, Natural Join, "
                            "Outer Join, Group By / Aggregate và ràng buộc toàn vẹn tham chiếu.",
                            "Relational Algebra Calculator (RelaX)",
                            "https://dbis-uibk.github.io/relax/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4: Ngôn ngữ truy vấn SQL nâng cao (DDL, DML, Trigger)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 4: JOIN, Subquery, Trigger & Stored Procedure",
                            "Thực hành viết truy vấn lồng nhau, CTE (WITH), Window Functions, "
                            "Stored Procedure và Trigger kiểm tra ràng buộc nghiệp vụ trong MySQL 8.4.",
                            "MySQL 8.4 Reference Manual",
                            "https://dev.mysql.com/doc/refman/8.4/en/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 5: Chuẩn hóa lược đồ (1NF, 2NF, 3NF, BCNF)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 5: Phụ thuộc hàm & Thuật toán tìm khóa",
                            "Bao đóng tập thuộc tính X+, phủ tối thiểu, phân rã bảo toàn thông tin (Lossless Join) "
                            "và bảo toàn phụ thuộc hàm lên 3NF / BCNF.",
                            "Database Normalization Overview",
                            "https://en.wikipedia.org/wiki/Database_normalization",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 6: Giao tác (ACID), Chỉ mục & Tối ưu truy vấn",
                        materials=_topic_materials(
                            "Tóm tắt Chương 6: B+ Tree Index, EXPLAIN & Transaction",
                            "Tính chất ACID, các mức cô lập (READ COMMITTED, REPEATABLE READ, SERIALIZABLE), "
                            "cơ chế khóa và đọc kế hoạch thực thi EXPLAIN.",
                            "MySQL InnoDB Transaction Model",
                            "https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-transaction-model.html",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 4: Ngôn ngữ truy vấn SQL nâng cao (DDL, DML, Trigger)",
                        title="Lab 5: Stored Procedure, Trigger & Function MySQL",
                        instructions=(
                            "Hoàn thiện kịch bản SQL `lab5.sql`: viết Stored Procedure thống kê đơn hàng, "
                            "Trigger kiểm tra tồn kho và Function tính điểm tích lũy trên MySQL 8.4."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("15.00"),
                        open_offset_days=-2,
                        due_offset_days=9,
                        cutoff_offset_days=11,
                    ),
                    AssignmentSpec(
                        topic_title="Chương 5: Chuẩn hóa lược đồ (1NF, 2NF, 3NF, BCNF)",
                        title="BTL Hệ CSDL: Thiết kế & Cài đặt hệ thống quản lý",
                        instructions=(
                            "Nhóm 3–4 sinh viên: thiết kế ERD/EERD, chuẩn hóa 3NF/BCNF, viết file SQL tạo bảng, "
                            "dữ liệu mẫu, trigger/procedure và giao diện truy vấn minh họa."
                        ),
                        mode="GROUP",
                        min_group_size=3,
                        max_group_size=4,
                        weight=Decimal("25.00"),
                        open_offset_days=-1,
                        due_offset_days=24,
                        cutoff_offset_days=27,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 4: Ngôn ngữ truy vấn SQL nâng cao (DDL, DML, Trigger)",
                        title="Quiz SQL & Chuẩn hóa lược đồ",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Trong SQL, mệnh đề nào được dùng để lọc kết quả sau khi đã nhóm với GROUP BY?",
                                ("WHERE", "HAVING", "ORDER BY", "DISTINCT"),
                                2,
                                "WHERE lọc từng dòng trước khi nhóm; HAVING lọc các nhóm sau GROUP BY.",
                            ),
                            _sc(
                                "Một lược đồ quan hệ ở dạng chuẩn 2NF nhưng vẫn có phụ thuộc bắc cầu từ khóa chính sang thuộc tính không khóa. Để đạt 3NF cần loại bỏ:",
                                (
                                    "Thuộc tính đa trị",
                                    "Phụ thuộc hàm bộ phận",
                                    "Phụ thuộc hàm bắc cầu",
                                    "Khóa ngoại",
                                ),
                                3,
                                "3NF yêu cầu không có thuộc tính không khóa nào phụ thuộc bắc cầu vào khóa ứng viên.",
                            ),
                            _tf(
                                "Mỗi quan hệ đạt chuẩn BCNF đều chắc chắn đạt chuẩn 3NF.",
                                True,
                                "BCNF là dạng chuẩn chặt hơn 3NF (mọi vế trái của phụ thuộc hàm không tầm thường đều là siêu khóa).",
                            ),
                            _sc(
                                "Mức cô lập giao tác mặc định của InnoDB trong MySQL 8.4 là gì?",
                                (
                                    "READ UNCOMMITTED",
                                    "READ COMMITTED",
                                    "REPEATABLE READ",
                                    "SERIALIZABLE",
                                ),
                                3,
                                "InnoDB mặc định sử dụng REPEATABLE READ với cơ chế MVCC và gap lock.",
                            ),
                            _tf(
                                "Phép INNER JOIN giữ lại cả những dòng không khớp ở bảng bên trái.",
                                False,
                                "Chỉ LEFT/RIGHT/FULL OUTER JOIN mới giữ lại các dòng không khớp.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Kịch bản thực hành MySQL 8.4 (hk252.sql & lab5.sql)",
                        body="Sinh viên cài đặt MySQL 8.4 hoặc Docker container trước buổi thực hành SQL tuần này.",
                    ),
                    AnnouncementSpec(
                        title="Quy định lập nhóm BTL Hệ Cơ sở Dữ liệu",
                        body="Các nhóm 3–4 thành viên đăng ký trên ELIO trước thứ Sáu tuần sau.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK261",
                section_code="L02",
                title="Hệ Cơ sở Dữ liệu · L02",
                state="OPEN",
                join_code="DBS262",
                join_code_enabled=True,
                learning_information="Lớp Hệ CSDL L02 — Thứ 5 (Tiết 1–3).",
                topics=(
                    TopicSpec(
                        title="Phần 1: Mô hình ERD & Quan hệ",
                        materials=_topic_materials(
                            "Slide ERD & Chuyển đổi sang bảng",
                            "Quy tắc 7 bước ánh xạ ERD/EERD sang lược đồ quan hệ.",
                            "MySQL Workbench Docs",
                            "https://dev.mysql.com/doc/workbench/en/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 2: SQL & Lập trình CSDL",
                        materials=_topic_materials(
                            "Hướng dẫn SQL Join, View & Trigger",
                            "Tổng hợp mẫu câu truy vấn SELECT, JOIN, GROUP BY và Trigger MySQL.",
                            "SQLZoo Interactive Tutorial",
                            "https://sqlzoo.net/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 3: Chuẩn hóa & Index",
                        materials=_topic_materials(
                            "Bài tập chuẩn hóa 3NF / BCNF",
                            "Ví dụ tìm khóa ứng viên và kiểm tra bảo toàn phụ thuộc hàm.",
                            "Use The Index, Luke",
                            "https://use-the-index-luke.com/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Phần 2: SQL & Lập trình CSDL",
                        title="Lab SQL (L02): Truy vấn nâng cao & View",
                        instructions="Viết 10 câu truy vấn SQL và 2 View trên schema mẫu `hk252.sql`.",
                        mode="INDIVIDUAL",
                        weight=Decimal("20.00"),
                        open_offset_days=-1,
                        due_offset_days=14,
                        cutoff_offset_days=16,
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Thông báo mở lớp CO2013 - L02",
                        body="Chào mừng các bạn lớp L02. Xem tài liệu Phần 1 và chuẩn bị môi trường MySQL.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK252",
                section_code="L01",
                title="Hệ Cơ sở Dữ liệu · HK252 (Lưu trữ)",
                state="ARCHIVED",
                join_code="DBS251",
                join_code_enabled=False,
                learning_information="Lớp Hệ Cơ sở Dữ liệu HK252 đã lưu trữ.",
                topics=(
                    TopicSpec(
                        title="HK252 — Tài liệu ERD & Đại số quan hệ",
                        materials=_topic_materials(
                            "Slide ERD HK252",
                            "Tài liệu thiết kế thực thể kết hợp học kỳ 252.",
                            "RelaX Calculator",
                            "https://dbis-uibk.github.io/relax/",
                        ),
                    ),
                    TopicSpec(
                        title="HK252 — Lab SQL & Trigger",
                        materials=_topic_materials(
                            "Đề Lab 1–5 HK252",
                            "Lưu trữ đề bài và script khởi tạo cơ sở dữ liệu mẫu.",
                            "MySQL 8.4 Docs",
                            "https://dev.mysql.com/doc/refman/8.4/en/",
                        ),
                    ),
                    TopicSpec(
                        title="HK252 — Ôn tập cuối kỳ",
                        materials=_topic_materials(
                            "Đề cương ôn tập CSDL",
                            "Hệ thống hóa chuẩn hóa BCNF, lịch khả tuần tự xung đột và 2PL.",
                            "PostgreSQL / MySQL Docs",
                            "https://dev.mysql.com/doc/",
                        ),
                    ),
                ),
            ),
        ),
    ),
    # 4. CO2017 — Hệ điều hành
    CourseSpec(
        course_code="CO2017",
        course_name="Hệ điều hành",
        credits=Decimal("3.0"),
        description=(
            "Nguyên lý thiết kế hệ điều hành: quản lý tiến trình/luồng, lập lịch CPU, "
            "đồng bộ hóa (Mutex, Semaphore), xử lý deadlock, quản lý bộ nhớ ảo và hệ thống tệp tin trên Linux."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Hệ điều hành · L01",
                state="OPEN",
                join_code="OPS261",
                join_code_enabled=True,
                learning_information=(
                    "Thực hành C trên môi trường Ubuntu Linux (fork, exec, pthread, semaphore). "
                    "BTL nhóm mô phỏng OS Scheduler & Paging."
                ),
                topics=(
                    TopicSpec(
                        title="Tuần 1–2: Tổng quan Hệ điều hành & Môi trường Linux",
                        materials=_topic_materials(
                            "Tóm tắt Lab 1: Linux, Shell & System Calls",
                            "Cấu trúc nhân (Kernel vs User Space), lời gọi hệ thống (System Calls), "
                            "biên dịch C với gcc/Makefile và công cụ gdb/strace.",
                            "Linux Man Pages",
                            "https://man7.org/linux/man-pages/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 3–4: Tiến trình, Luồng & Điều phối CPU",
                        materials=_topic_materials(
                            "Tóm tắt: PCB, fork()/exec(), POSIX Threads & CPU Scheduling",
                            "Vòng đời tiến trình, chuyển ngữ cảnh (Context Switch), đa luồng với pthread. "
                            "Thuật toán lập lịch: FCFS, SJF, SRTF, Round Robin và MLFQ.",
                            "OSTEP — Processes & Scheduling",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 5–6: Đồng bộ hóa tiến trình & Deadlock",
                        materials=_topic_materials(
                            "Tóm tắt: Critical Section, Mutex, Semaphore & Bài toán Producer-Consumer",
                            "Điều kiện xảy ra Deadlock (Coffman conditions), đồ thị cấp phát tài nguyên "
                            "và thuật toán Banker tránh tắc nghẽn.",
                            "OSTEP — Concurrency",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 7–8: Quản lý bộ nhớ & Bộ nhớ ảo (Paging)",
                        materials=_topic_materials(
                            "Tóm tắt: Paging, Multi-level Page Table, TLB & Page Replacement",
                            "Chuyển đổi địa chỉ ảo sang vật lý, lỗi trang (Page Fault) và thuật toán thay trang "
                            "FIFO, LRU, Clock (Second Chance).",
                            "OSTEP — Virtual Memory",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 9–10: Hệ thống tệp tin & Nhập/Xuất",
                        materials=_topic_materials(
                            "Tóm tắt: Inode, FAT, Ext4 & Disk Scheduling",
                            "Cấu trúc thư mục, bảng Inode trong Unix/Linux, cấp phát khối liên tục/liên kết/chỉ mục "
                            "và journaling file system.",
                            "OSTEP — Persistence",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Tuần 1–2: Tổng quan Hệ điều hành & Môi trường Linux",
                        title="Lab 1: Linux, System Calls & Quản lý tiến trình",
                        instructions=(
                            "Viết chương trình C tạo cây tiến trình bằng `fork()`, giao tiếp qua `pipe()` "
                            "và xử lý tín hiệu `SIGINT`. Nộp mã nguồn + Makefile."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("15.00"),
                        open_offset_days=-2,
                        due_offset_days=8,
                        cutoff_offset_days=10,
                    ),
                    AssignmentSpec(
                        topic_title="Tuần 7–8: Quản lý bộ nhớ & Bộ nhớ ảo (Paging)",
                        title="BTL Hệ điều hành: Bộ lập lịch MLQ & Quản lý bộ nhớ ảo",
                        instructions=(
                            "Nhóm 2–4 sinh viên: hoàn thiện mô phỏng bộ lập lịch Multi-Level Queue (MLQ) "
                            "và cơ chế cấp phát/giải phóng khung trang bộ nhớ ảo trên bộ khung C cung cấp sẵn."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=4,
                        weight=Decimal("30.00"),
                        open_offset_days=0,
                        due_offset_days=25,
                        cutoff_offset_days=28,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Tuần 5–6: Đồng bộ hóa tiến trình & Deadlock",
                        title="Quiz Tiến trình, Đồng bộ hóa & Deadlock",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Trong Unix/Linux, lời gọi hệ thống `fork()` trả về giá trị nào cho tiến trình con?",
                                (
                                    "-1",
                                    "0",
                                    "PID của tiến trình cha",
                                    "PID của chính tiến trình con",
                                ),
                                2,
                                "`fork()` trả về 0 cho tiến trình con và trả về PID của con cho tiến trình cha.",
                            ),
                            _sc(
                                "Bốn điều kiện Coffman gây ra Deadlock gồm Mutual Exclusion, Hold and Wait, Circular Wait và:",
                                ("Preemption", "No Preemption", "Starvation", "Context Switch"),
                                2,
                                "Điều kiện thứ tư là No Preemption (tài nguyên không thể bị thu hồi cưỡng bức).",
                            ),
                            _tf(
                                "Các luồng (Threads) trong cùng một tiến trình dùng chung không gian địa chỉ (heap, biến toàn cục) nhưng có stack riêng.",
                                True,
                                "Mỗi thread có thanh ghi và stack riêng, dùng chung code/data/heap của process.",
                            ),
                            _sc(
                                "Thuật toán lập lịch CPU nào đảm bảo thời gian chờ trung bình tối ưu nếu biết trước thời gian chạy của các tiến trình?",
                                ("FCFS", "Round Robin", "SJF / SRTF", "Priority"),
                                3,
                                "Shortest Job First (và phiên bản preemptive SRTF) tối thiểu hóa average waiting time.",
                            ),
                            _tf(
                                "Thuật toán thay trang FIFO không bao giờ gặp hiện tượng nghịch lý Belady (tăng số khung trang lại tăng số page fault).",
                                False,
                                "FIFO có thể gặp nghịch lý Belady; LRU là thuật toán ngăn xếp nên không gặp.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Hướng dẫn chuẩn bị máy ảo Ubuntu cho môn Hệ điều hành",
                        body="Sinh viên cài đặt Ubuntu 24.04 hoặc WSL2 với gcc, make, valgrind trước khi làm Lab 1.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK252",
                section_code="L01",
                title="Hệ điều hành · HK252 (Lưu trữ)",
                state="ARCHIVED",
                join_code="OPS251",
                join_code_enabled=False,
                learning_information="Lớp Hệ điều hành HK252 đã lưu trữ.",
                topics=(
                    TopicSpec(
                        title="HK252 — Linux & Tiến trình",
                        materials=_topic_materials(
                            "Slide Hệ điều hành Phần 1 (HK252)",
                            "Khái niệm kernel, tiến trình và lập lịch CPU.",
                            "OSTEP Book",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                    TopicSpec(
                        title="HK252 — Đồng bộ hóa & Deadlock",
                        materials=_topic_materials(
                            "Slide Đồng bộ hóa (HK252)",
                            "Mutex, Condition Variable, Semaphore và Banker.",
                            "POSIX Threads Guide",
                            "https://man7.org/linux/man-pages/man7/pthreads.7.html",
                        ),
                    ),
                    TopicSpec(
                        title="HK252 — Bộ nhớ ảo & Hệ thống file",
                        materials=_topic_materials(
                            "Slide Bộ nhớ ảo & File System (HK252)",
                            "Paging, TLB, Inode và cấu trúc đĩa.",
                            "OSTEP Virtual Memory",
                            "https://pages.cs.wisc.edu/~remzi/OSTEP/",
                        ),
                    ),
                ),
            ),
        ),
    ),
    # 5. CO2039 — Lập trình Nâng cao
    CourseSpec(
        course_code="CO2039",
        course_name="Lập trình Nâng cao",
        credits=Decimal("3.0"),
        description=(
            "Thiết kế phần mềm hướng đối tượng nâng cao, nguyên lý SOLID, các mẫu thiết kế (Design Patterns), "
            "lập trình hàm, generics, lập trình bất đồng bộ/đa luồng và kiểm thử đơn vị."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Lập trình Nâng cao · L01",
                state="OPEN",
                join_code="ADV261",
                join_code_enabled=True,
                learning_information=(
                    "Ngôn ngữ trọng tâm: Java / TypeScript / Python. "
                    "Tập trung vào clean architecture, Design Patterns và unit testing."
                ),
                topics=(
                    TopicSpec(
                        title="Phần 1: Thiết kế hướng đối tượng & Nguyên lý SOLID",
                        materials=_topic_materials(
                            "Tóm tắt Phần 1: 5 nguyên lý SOLID & Composition over Inheritance",
                            "Single Responsibility, Open/Closed, Liskov Substitution, Interface Segregation, "
                            "Dependency Inversion và cách giảm coupling trong hệ thống lớn.",
                            "Refactoring Guru — SOLID",
                            "https://refactoring.guru/design-patterns",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 2: Mẫu thiết kế (Creational & Structural Patterns)",
                        materials=_topic_materials(
                            "Tóm tắt Phần 2: Factory, Builder, Singleton, Adapter, Decorator, Strategy",
                            "Phân tích bài toán thực tế áp dụng Builder cho object phức tạp, "
                            "Strategy để hoán đổi thuật toán và Observer cho kiến trúc hướng sự kiện.",
                            "Refactoring Guru — Catalog",
                            "https://refactoring.guru/design-patterns/catalog",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 3: Lập trình hàm, Generics & Xử lý ngoại lệ",
                        materials=_topic_materials(
                            "Tóm tắt Phần 3: Higher-Order Functions, Lambda & Type Safety",
                            "Hàm thuần khiết (Pure Functions), bất biến dữ liệu, Stream/Map/Filter/Reduce "
                            "và thiết kế hệ thống phân cấp Exception rõ ràng.",
                            "Python Typing & Functional Docs",
                            "https://docs.python.org/3/library/typing.html",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 4: Lập trình đa luồng & Kiểm thử đơn vị",
                        materials=_topic_materials(
                            "Tóm tắt Phần 4: Thread Pool, Async/Await & Unit Testing",
                            "So sánh đa luồng đồng bộ vs bất đồng bộ (Event Loop), xử lý Race Condition "
                            "và viết test với pytest / JUnit theo mô hình AAA (Arrange-Act-Assert).",
                            "Pytest Documentation",
                            "https://docs.pytest.org/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Phần 2: Mẫu thiết kế (Creational & Structural Patterns)",
                        title="BTL 1 - Phần A: Thiết kế kiến trúc & Mẫu thiết kế",
                        instructions=(
                            "Xây dựng module mô phỏng hệ thống đặt vé/đơn hàng áp dụng tối thiểu 3 Design Patterns "
                            "(Factory, Strategy, Observer) kèm sơ đồ lớp UML và bộ unit test đạt >= 80% coverage."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("20.00"),
                        open_offset_days=-2,
                        due_offset_days=11,
                        cutoff_offset_days=13,
                    ),
                    AssignmentSpec(
                        topic_title="Phần 4: Lập trình đa luồng & Kiểm thử đơn vị",
                        title="BTL 2: Xây dựng ứng dụng đa luồng hoàn chỉnh",
                        instructions=(
                            "Nhóm 2–3 sinh viên: phát triển ứng dụng xử lý tác vụ nền theo mô hình Producer-Consumer "
                            "sử dụng Thread Pool, ghi log an toàn luồng và có kiểm thử tự động."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=3,
                        weight=Decimal("25.00"),
                        open_offset_days=0,
                        due_offset_days=23,
                        cutoff_offset_days=26,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Phần 1: Thiết kế hướng đối tượng & Nguyên lý SOLID",
                        title="Quiz SOLID & Design Patterns",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Nguyên lý Open/Closed (OCP) trong SOLID phát biểu rằng các thực thể phần mềm nên:",
                                (
                                    "Mở cho chỉnh sửa, đóng cho mở rộng",
                                    "Mở cho mở rộng, đóng cho chỉnh sửa",
                                    "Luôn dùng kế thừa đa tầng",
                                    "Không sử dụng interface",
                                ),
                                2,
                                "Open for extension, closed for modification: thêm hành vi mới qua trừu tượng hóa mà không sửa code ổn định.",
                            ),
                            _sc(
                                "Mẫu thiết kế nào phù hợp nhất khi muốn hoán đổi linh hoạt các thuật toán tính phí giao hàng tại runtime?",
                                ("Singleton", "Strategy", "Builder", "Facade"),
                                2,
                                "Strategy đóng gói từng thuật toán vào các lớp triển khai chung một interface.",
                            ),
                            _tf(
                                "Dependency Inversion Principle khuyến khích module cấp cao phụ thuộc vào abstraction thay vì chi tiết cài đặt cấp thấp.",
                                True,
                                "Cả module cấp cao và cấp thấp đều phụ thuộc vào giao diện trừu tượng.",
                            ),
                            _sc(
                                "Mẫu thiết kế thuộc nhóm Structural dùng để gắn thêm hành vi cho đối tượng một cách linh hoạt mà không cần tạo quá nhiều lớp con là:",
                                ("Decorator", "Factory Method", "Prototype", "Command"),
                                1,
                                "Decorator bọc đối tượng gốc để mở rộng hành vi động lúc chạy.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Khởi động BTL 1 - Phần A (CO2039)",
                        body="Đề bài BTL 1 - Phần A đã mở. Chú ý áp dụng đúng SOLID và viết unit test đầy đủ.",
                    ),
                ),
            ),
        ),
    ),
    # 6. CO3093 — Mạng Máy tính
    CourseSpec(
        course_code="CO3093",
        course_name="Mạng Máy tính",
        credits=Decimal("3.0"),
        description=(
            "Kiến trúc phân tầng TCP/IP, giao thức tầng ứng dụng (HTTP, DNS), tầng giao vận (TCP, UDP), "
            "định tuyến và đánh địa chỉ IP (IPv4, Subnetting, DHCP), lập trình Socket và phân tích gói tin Wireshark."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Mạng Máy tính · L01",
                state="OPEN",
                join_code="NET261",
                join_code_enabled=True,
                learning_information=(
                    "Thực hành với Cisco Packet Tracer, Wireshark và Python Socket (client.py / server.py)."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 1: Tổng quan Mạng máy tính & Mô hình OSI/TCP-IP",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1: Chuyển mạch gói & Độ trễ mạng",
                            "So sánh mô hình 7 tầng OSI và 5 tầng TCP/IP. Phân biệt 4 loại độ trễ: "
                            "processing, queuing, transmission và propagation delay.",
                            "Kurose & Ross Companion",
                            "https://gaia.cs.umass.edu/kurose_ross/index.php",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 2: Tầng ứng dụng (HTTP, DNS, Socket Programming)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 2: HTTP/1.1 vs HTTP/2, DNS & Socket TCP/UDP",
                            "Cơ chế truy vấn DNS đệ quy/lặp, bản ghi A/AAAA/CNAME/MX, "
                            "cấu trúc thông điệp HTTP và mô hình lập trình Socket Python.",
                            "Python Socket Programming HOWTO",
                            "https://docs.python.org/3/howto/sockets.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Tầng giao vận (TCP, UDP & Wireshark)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Bắt tay 3 bước TCP, Kiểm soát tắc nghẽn & UDP",
                            "So sánh TCP tin cậy (3-way handshake, sequence/ack, flow & congestion control) với UDP. "
                            "Phân tích file capture Wireshark (chap3-tcp.pcapng, chap3-udp.pcapng).",
                            "Wireshark User's Guide",
                            "https://www.wireshark.org/docs/wsug_html_chunked/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4: Tầng mạng (IPv4, Subnetting, DHCP, ICMP)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 4: Chia mạng con CIDR, DHCP DORA & ICMP Ping/Tracert",
                            "Tính toán Subnet Mask, địa chỉ mạng, broadcast. Quy trình cấp phát IP động DHCP (DORA) "
                            "và cơ chế gói tin ICMP Echo Request/Reply, TTL Exceeded.",
                            "CIDR & Subnet Calculator Guide",
                            "https://datatracker.ietf.org/doc/html/rfc4632",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 5: Tầng liên kết dữ liệu & Thiết bị mạng",
                        materials=_topic_materials(
                            "Tóm tắt Chương 5: Địa chỉ MAC, ARP, Switch & VLAN",
                            "Cơ chế hoạt động của ARP, bảng chuyển mạch của Switch (Self-learning) "
                            "và chia VLAN trên thiết bị mạng.",
                            "Cisco Packet Tracer Overview",
                            "https://www.netacad.com/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 5: Tầng liên kết dữ liệu & Thiết bị mạng",
                        title="Lab 1: Cấu hình thiết bị mạng & Packet Tracer",
                        instructions=(
                            "Thực hiện theo tài liệu Lab 1 (CO3094/CO3093): thiết kế topology mạng LAN nhiều VLAN, "
                            "cấu hình DHCP/DNS Server trên Packet Tracer và kiểm tra kết nối bằng ping/tracert."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("15.00"),
                        open_offset_days=-2,
                        due_offset_days=9,
                        cutoff_offset_days=11,
                    ),
                    AssignmentSpec(
                        topic_title="Chương 3: Tầng giao vận (TCP, UDP & Wireshark)",
                        title="Lab 2: Lập trình Socket Client-Server & Phân tích Wireshark",
                        instructions=(
                            "Hoàn thiện `server.py` và `client.py` truyền tệp qua TCP socket, đồng thời bắt gói tin "
                            "bằng Wireshark để phân tích bắt tay 3 bước, RTT và đóng kết nối 4 bước."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("20.00"),
                        open_offset_days=0,
                        due_offset_days=18,
                        cutoff_offset_days=20,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 3: Tầng giao vận (TCP, UDP & Wireshark)",
                        title="Quiz TCP/UDP, DNS & Subnetting",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Cặp giao thức – cổng mặc định nào sau đây là ĐÚNG?",
                                ("HTTP – 22", "DNS – 53", "HTTPS – 80", "SSH – 443"),
                                2,
                                "DNS sử dụng cổng 53 (UDP/TCP); HTTP dùng 80, HTTPS dùng 443, SSH dùng 22.",
                            ),
                            _sc(
                                "Trong mạng con `192.168.10.0/26`, số lượng địa chỉ IP khả dụng tối đa cho host là:",
                                ("30", "62", "64", "126"),
                                2,
                                "/26 còn 6 bit cho host -> 2^6 - 2 = 62 địa chỉ (trừ địa chỉ mạng và broadcast).",
                            ),
                            _tf(
                                "Quy trình thiết lập kết nối TCP sử dụng cơ chế bắt tay 3 bước (SYN, SYN-ACK, ACK).",
                                True,
                                "TCP thiết lập kết nối song công và đồng bộ sequence number qua 3 bước.",
                            ),
                            _sc(
                                "Thứ tự 4 thông điệp trong quy trình cấp phát IP động của DHCP là:",
                                (
                                    "Request -> Offer -> Discover -> Ack",
                                    "Discover -> Offer -> Request -> Ack",
                                    "Offer -> Discover -> Ack -> Request",
                                    "Discover -> Request -> Offer -> Ack",
                                ),
                                2,
                                "Viết tắt DORA: Discover, Offer, Request, Acknowledge.",
                            ),
                            _tf(
                                "Giao thức UDP đảm bảo các gói tin đến đích đúng thứ tự và tự động truyền lại gói tin mất.",
                                False,
                                "UDP là giao thức không kết nối và không đảm bảo độ tin cậy; TCP mới làm việc đó.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Tài liệu thực hành Lab 1 & Wireshark Captures",
                        body="Sinh viên kiểm tra bộ file pcapng (TCP/UDP/DHCP/ICMP) để đối chiếu kết quả Lab.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK261",
                section_code="L02",
                title="Mạng Máy tính · L02",
                state="OPEN",
                join_code="NET262",
                join_code_enabled=True,
                learning_information="Lớp Mạng Máy tính L02 — Thực hành chiều Thứ 6.",
                topics=(
                    TopicSpec(
                        title="Chương 1–2: Mô hình phân tầng & HTTP/DNS",
                        materials=_topic_materials(
                            "Slide Chương 1–2 (L02)",
                            "Tổng quan kiến trúc mạng, độ trễ và giao thức ứng dụng.",
                            "MDN HTTP Overview",
                            "https://developer.mozilla.org/en-US/docs/Web/HTTP/Overview",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Tầng giao vận & Socket",
                        materials=_topic_materials(
                            "Hướng dẫn Socket Python (L02)",
                            "Cách xây dựng TCP echo server xử lý nhiều kết nối.",
                            "Python Socket Docs",
                            "https://docs.python.org/3/library/socket.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4–5: IPv4, Subnetting & Ethernet",
                        materials=_topic_materials(
                            "Bài tập chia mạng con CIDR",
                            "Các dạng bài tập chia subnet VLSM và định tuyến tĩnh.",
                            "IETF RFC Index",
                            "https://www.ietf.org/standards/rfcs/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 3: Tầng giao vận & Socket",
                        title="Lab Socket (L02): Chat Client-Server",
                        instructions="Xây dựng ứng dụng chat đơn giản qua TCP Socket bằng Python.",
                        mode="INDIVIDUAL",
                        weight=Decimal("20.00"),
                        open_offset_days=-1,
                        due_offset_days=15,
                        cutoff_offset_days=17,
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Thông báo khai giảng lớp CO3093 - L02",
                        body="Các bạn tải Packet Tracer và Wireshark trước buổi thực hành đầu tiên.",
                    ),
                ),
            ),
        ),
    ),
    # 7. CO3001 — Công nghệ Phần mềm
    CourseSpec(
        course_code="CO3001",
        course_name="Công nghệ Phần mềm",
        credits=Decimal("3.0"),
        description=(
            "Quy trình kỹ nghệ phần mềm hiện đại: mô hình Agile/Scrum, phân tích yêu cầu, "
            "kiến trúc phần mềm (Layered, Event-Driven, Microservices, MLOps), kiểm thử, CI/CD và vận hành."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Công nghệ Phần mềm · L01",
                state="OPEN",
                join_code="SWE261",
                join_code_enabled=True,
                learning_information=(
                    "Đồ án nhóm xây dựng sản phẩm phần mềm hoàn chỉnh theo mô hình Milestone (M1–M4) "
                    "kèm Seminar chuyên đề kiến trúc."
                ),
                topics=(
                    TopicSpec(
                        title="Tuần 1–2: Quy trình phát triển phần mềm (Agile/Scrum)",
                        materials=_topic_materials(
                            "Tóm tắt Tuần 1–2: Waterfall vs Agile, Scrum Roles & Artifacts",
                            "So sánh mô hình thác nước, xoắn ốc và Agile/Scrum. Vai trò Product Owner, Scrum Master, "
                            "Development Team; Product Backlog, Sprint Backlog và Definition of Done.",
                            "Scrum Guide Official",
                            "https://scrumguides.org/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 3–4: Kỹ nghệ yêu cầu & Đặc tả Use Case",
                        materials=_topic_materials(
                            "Tóm tắt Tuần 3–4: Yêu cầu chức năng, phi chức năng & SRS",
                            "Kỹ thuật khơi gợi yêu cầu, viết User Story (INVEST), đặc tả Use Case "
                            "và kiểm tra tính nhất quán giữa giao diện – nghiệp vụ – dữ liệu.",
                            "OpenAPI Specification",
                            "https://swagger.io/specification/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 5–6: Kiến trúc phần mềm & MLOps Architecture Styles",
                        materials=_topic_materials(
                            "Tóm tắt Tuần 5–6: Layered, Hexagonal, Microservices & MLOps",
                            "Đánh đổi kiến trúc (Trade-offs), Clean/Layered Architecture, API Gateway, "
                            "và các phong cách kiến trúc MLOps (Batch, Streaming, Feature Store, Model Registry).",
                            "Architecture Patterns — Martin Fowler",
                            "https://martinfowler.com/architecture/",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 7–8: Kiểm thử phần mềm, CI/CD & Đảm bảo chất lượng",
                        materials=_topic_materials(
                            "Tóm tắt Tuần 7–8: Kim tự tháp kiểm thử & GitHub Actions CI",
                            "Unit Test, Integration Test, Contract Test, E2E Test. Thiết lập pipeline CI tự động "
                            "chạy linter (Ruff/ESLint), test trên container và build Docker image.",
                            "GitHub Actions Docs",
                            "https://docs.github.com/en/actions",
                        ),
                    ),
                    TopicSpec(
                        title="Tuần 9–10: Triển khai vận hành, Backup & Nghiệm thu",
                        materials=_topic_materials(
                            "Tóm tắt Tuần 9–10: Reverse Proxy, TLS, Backup & Diễn tập Restore",
                            "Triển khai Docker Compose trên VM với Caddy TLS tự động, kiểm tra readiness/liveness, "
                            "sao lưu checksum SHA-256 và diễn tập phục hồi (Disaster Recovery).",
                            "The Twelve-Factor App",
                            "https://12factor.net/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Tuần 5–6: Kiến trúc phần mềm & MLOps Architecture Styles",
                        title="Milestone 2: Đặc tả kiến trúc & Thiết kế hệ thống",
                        instructions=(
                            "Nhóm 3–5 sinh viên: nộp tài liệu Milestone 2 (M2) gồm kiến trúc tổng thể, "
                            "sơ đồ ER cơ sở dữ liệu, hợp đồng API OpenAPI và kế hoạch kiểm thử."
                        ),
                        mode="GROUP",
                        min_group_size=3,
                        max_group_size=5,
                        weight=Decimal("25.00"),
                        open_offset_days=-2,
                        due_offset_days=14,
                        cutoff_offset_days=16,
                    ),
                    AssignmentSpec(
                        topic_title="Tuần 5–6: Kiến trúc phần mềm & MLOps Architecture Styles",
                        title="Seminar Nhóm: Nghiên cứu MLOps Architecture Styles",
                        instructions=(
                            "Nhóm 3–5 sinh viên: biên soạn báo cáo LaTeX/PDF phân tích các phong cách kiến trúc MLOps "
                            "kèm video thuyết trình demo và slide tổng hợp."
                        ),
                        mode="GROUP",
                        min_group_size=3,
                        max_group_size=5,
                        weight=Decimal("20.00"),
                        open_offset_days=-1,
                        due_offset_days=22,
                        cutoff_offset_days=25,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Tuần 7–8: Kiểm thử phần mềm, CI/CD & Đảm bảo chất lượng",
                        title="Quiz Agile, Kiến trúc & Kiểm thử phần mềm",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Trong Scrum, tài liệu/danh sách nào chứa toàn bộ yêu cầu đã sắp xếp ưu tiên của sản phẩm?",
                                (
                                    "Sprint Backlog",
                                    "Product Backlog",
                                    "Increment",
                                    "Burndown Chart",
                                ),
                                2,
                                "Product Backlog là danh sách duy nhất chứa mọi tính năng và cải tiến của sản phẩm.",
                            ),
                            _sc(
                                "Theo kim tự tháp kiểm thử (Test Pyramid), loại kiểm thử nào nên chiếm số lượng nhiều nhất và chạy nhanh nhất?",
                                (
                                    "E2E UI Test",
                                    "Manual Exploratory Test",
                                    "Unit Test",
                                    "Load Test",
                                ),
                                3,
                                "Unit Test nằm ở đáy kim tự tháp: cô lập, nhanh, ổn định và số lượng lớn.",
                            ),
                            _tf(
                                "Yêu cầu phi chức năng (Non-functional Requirements) mô tả các thuộc tính chất lượng như hiệu năng, bảo mật và tính sẵn sàng.",
                                True,
                                "Functional mô tả hệ thống làm gì; Non-functional mô tả hệ thống vận hành tốt đến mức nào.",
                            ),
                            _sc(
                                "Trong Docker production, việc chạy kiểm thử phục hồi (Restore Drill) nhằm mục đích chính là:",
                                (
                                    "Tăng dung lượng ổ đĩa",
                                    "Xác minh bản backup thực sự khôi phục được dữ liệu và dịch vụ",
                                    "Thay thế hoàn toàn CI/CD",
                                    "Bỏ qua migration schema",
                                ),
                                2,
                                "Một bản backup chỉ có giá trị khi đã được kiểm chứng restore thành công và toàn vẹn checksum.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Hướng dẫn nộp Milestone 2 (Đồ án Công nghệ Phần mềm)",
                        body="Các nhóm lưu ý kiểm tra kỹ OpenAPI schema và ERD trước khi nộp M2 trên ELIO.",
                    ),
                    AnnouncementSpec(
                        title="Lịch thuyết trình Seminar MLOps Architecture Styles",
                        body="Mỗi nhóm chuẩn bị tối đa 15 phút trình bày và 5 phút hỏi đáp.",
                    ),
                ),
            ),
            OfferingSpec(
                semester="HK261",
                section_code="L02",
                title="Công nghệ Phần mềm · L02 (Bản nháp)",
                state="DRAFT",
                join_code="SWE262",
                join_code_enabled=False,
                learning_information="Lớp L02 đang được giảng viên chuẩn bị đề cương trước khi mở lớp.",
                topics=(
                    TopicSpec(
                        title="Dự thảo Tuần 1: Đề cương môn học Công nghệ Phần mềm",
                        materials=_topic_materials(
                            "Đề cương nháp CO3001 L02",
                            "Nội dung đang biên tập — sẽ công bố chính thức khi mở lớp L02.",
                            "Scrum Guide",
                            "https://scrumguides.org/",
                            status="DRAFT",
                        ),
                    ),
                    TopicSpec(
                        title="Dự thảo Tuần 2: Phân công nhóm đồ án",
                        materials=_topic_materials(
                            "Mẫu phân công vai trò trong nhóm (Nháp)",
                            "Gợi ý phân chia Frontend, Backend, QA và DevOps cho đồ án 4–5 người.",
                            "OpenAPI Guide",
                            "https://swagger.io/",
                            status="DRAFT",
                        ),
                    ),
                ),
            ),
        ),
    ),
    # 8. CO3117 — Học máy
    CourseSpec(
        course_code="CO3117",
        course_name="Học máy",
        credits=Decimal("3.0"),
        description=(
            "Nền tảng học có giám sát và không giám sát: hồi quy, phân lớp, cây quyết định, "
            "phương pháp tập hợp (Ensemble), mạng nơ-ron, xử lý ngôn ngữ tự nhiên (NLP) và đánh giá mô hình."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Học máy · L01",
                state="OPEN",
                join_code="MLA261",
                join_code_enabled=True,
                learning_information=(
                    "Bài tập lớn thực hành trên bộ dữ liệu GoEmotions (phân loại cảm xúc đa nhãn) "
                    "với scikit-learn và PyTorch."
                ),
                topics=(
                    TopicSpec(
                        title="Phần 1: Hồi quy tuyến tính, Logistic & Chính quy hóa",
                        materials=_topic_materials(
                            "Tóm tắt Phần 1: Gradient Descent, Ridge (L2) & Lasso (L1)",
                            "Hàm mất mát MSE và Cross-Entropy, đánh đổi Bias-Variance, "
                            "và cách dùng L1/L2 Regularization để chống overfitting.",
                            "Scikit-Learn Supervised Learning",
                            "https://scikit-learn.org/stable/supervised_learning.html",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 2: Cây quyết định, Random Forest & Gradient Boosting",
                        materials=_topic_materials(
                            "Tóm tắt Phần 2: Gini, Entropy, Bagging & Boosting",
                            "Cách chọn thuộc tính tách nút theo Information Gain / Gini Impurity. "
                            "So sánh Random Forest (giảm variance) và XGBoost/LightGBM (giảm bias).",
                            "XGBoost Documentation",
                            "https://xgboost.readthedocs.io/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 3: Mạng nơ-ron & Xử lý ngôn ngữ tự nhiên (NLP)",
                        materials=_topic_materials(
                            "Tóm tắt Phần 3: TF-IDF, Word Embeddings & Transformer",
                            "Biểu diễn văn bản từ Bag-of-Words/TF-IDF đến Word2Vec và Pre-trained Transformers "
                            "cho bài toán phân loại cảm xúc đa nhãn (Multi-label Classification).",
                            "Hugging Face NLP Course",
                            "https://huggingface.co/learn/nlp-course/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 4: Đánh giá mô hình & Triển khai",
                        materials=_topic_materials(
                            "Tóm tắt Phần 4: Precision, Recall, Macro-F1 & Cross-Validation",
                            "Đánh giá bài toán mất cân bằng lớp bằng Macro/Micro F1-score, ROC-AUC, "
                            "Stratified K-Fold và đóng gói pipeline suy luận.",
                            "Scikit-Learn Model Evaluation",
                            "https://scikit-learn.org/stable/modules/model_evaluation.html",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Phần 3: Mạng nơ-ron & Xử lý ngôn ngữ tự nhiên (NLP)",
                        title="ML Assignment: Phân loại cảm xúc đa nhãn GoEmotions",
                        instructions=(
                            "Nhóm 2–4 sinh viên: xây dựng pipeline tiền xử lý văn bản, trích xuất đặc trưng "
                            "và so sánh ít nhất 3 mô hình (Logistic Regression, LinearSVC, Neural Net/Transformer) "
                            "trên tập GoEmotions. Nộp mã nguồn + báo cáo so sánh F1-score."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=4,
                        weight=Decimal("30.00"),
                        open_offset_days=-2,
                        due_offset_days=20,
                        cutoff_offset_days=23,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Phần 4: Đánh giá mô hình & Triển khai",
                        title="Quiz Overfitting, Cross-Validation & NLP",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Hiện tượng mô hình đạt độ chính xác rất cao trên tập huấn luyện nhưng kém trên tập kiểm tra gọi là:",
                                ("Underfitting", "Overfitting", "Data Leakage", "Feature Scaling"),
                                2,
                                "Overfitting xảy ra khi mô hình học cả nhiễu của tập train nên tổng quát hóa kém.",
                            ),
                            _sc(
                                "Trên dữ liệu mất cân bằng lớp nghiêm trọng (99% âm, 1% dương), chỉ số nào phản ánh tốt hơn Accuracy?",
                                ("Accuracy", "F1-score & PR-AUC", "MSE", "R-squared"),
                                2,
                                "Accuracy dễ gây hiểu nhầm trên dữ liệu lệch; F1-score cân bằng giữa Precision và Recall.",
                            ),
                            _tf(
                                "Chuẩn hóa đặc trưng (StandardScaler) phải được fit trên toàn bộ tập dữ liệu trước khi chia train/test.",
                                False,
                                "Làm vậy gây Data Leakage; phải fit trên tập train rồi transform tập validation/test.",
                            ),
                            _sc(
                                "Trong phân loại đa nhãn (Multi-label), hàm kích hoạt phù hợp ở tầng đầu ra là:",
                                ("Softmax", "Sigmoid độc lập cho từng nhãn", "ReLU", "Linear"),
                                2,
                                "Mỗi nhãn có thể đúng độc lập nên dùng Sigmoid + Binary Cross-Entropy.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Phát hành đề bài ML Assignment (GoEmotions)",
                        body="Các bạn xem file PROJECT_REQUIREMENTS.md và lập nhóm 2–4 người trước thứ Sáu.",
                    ),
                ),
            ),
        ),
    ),
    # 9. CO2011 — Mô hình hóa Toán học
    CourseSpec(
        course_code="CO2011",
        course_name="Mô hình hóa Toán học",
        credits=Decimal("3.0"),
        description=(
            "Mô hình hóa bài toán khoa học máy tính bằng công cụ toán học: Logic bậc nhất, "
            "Ôtômat hữu hạn, Quy hoạch tuyến tính & Quy hoạch nguyên (LP/ILP), Hệ động lực và Tối ưu lồi."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Mô hình hóa Toán học · L01",
                state="OPEN",
                join_code="MHH261",
                join_code_enabled=True,
                learning_information="Sử dụng Python (PuLP / SciPy / CVXPY) để giải các mô hình LP/ILP.",
                topics=(
                    TopicSpec(
                        title="Chương 1: Logic bậc nhất & Kiểm chứng chương trình",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1: Logic mệnh đề, Vị từ & Hoare Logic",
                            "Diễn đạt đặc tả bằng lượng từ (forall, exists), bất biến vòng lặp (Loop Invariant) "
                            "và kiểm chứng tính đúng đắn bộ ba Hoare {P} C {Q}.",
                            "SAT/SMT Solver Z3 Guide",
                            "https://microsoft.github.io/z3guide/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 2: Ôtômat hữu hạn & Ngôn ngữ hình thức",
                        materials=_topic_materials(
                            "Tóm tắt Chương 2: DFA, NFA, Biểu thức chính quy & Bổ đề Bơm",
                            "Chuyển đổi NFA sang DFA bằng tập con (Subset Construction), tối thiểu hóa DFA "
                            "và chứng minh ngôn ngữ không chính quy bằng Pumping Lemma.",
                            "JFLAP Automata Tool",
                            "https://www.jflap.org/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Quy hoạch tuyến tính & Quy hoạch nguyên (LP/ILP)",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Bài toán tối ưu tuyến tính, Đối ngẫu & Nhánh cận",
                            "Lập mô hình hàm mục tiêu và hệ ràng buộc bất đẳng thức, phương pháp Đơn hình (Simplex) "
                            "và giải Quy hoạch nguyên (Integer Linear Programming) bằng Branch-and-Bound.",
                            "CVXPY & Optimization Docs",
                            "https://www.cvxpy.org/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4: Hệ động lực & Tối ưu lồi",
                        materials=_topic_materials(
                            "Tóm tắt Chương 4: Chuỗi Markov, Tập lồi & Điều kiện KKT",
                            "Phân tích trạng thái cân bằng của hệ động lực rời rạc, kiểm tra hàm lồi "
                            "và ứng dụng điều kiện Karush-Kuhn-Tucker (KKT) theo sách Boyd & Vandenberghe.",
                            "Boyd & Vandenberghe — Convex Optimization",
                            "https://web.stanford.edu/~boyd/cvxbook/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 3: Quy hoạch tuyến tính & Quy hoạch nguyên (LP/ILP)",
                        title="Bài tập Chương 3: Lập mô hình Quy hoạch nguyên (ILP)",
                        instructions=(
                            "Giải các bài toán xếp lịch thi và phân công tài nguyên (tài liệu BT Chương 3) "
                            "bằng cách lập mô hình ILP và cài đặt kiểm chứng bằng Python (SciPy/PuLP)."
                        ),
                        mode="INDIVIDUAL",
                        weight=Decimal("25.00"),
                        open_offset_days=-2,
                        due_offset_days=14,
                        cutoff_offset_days=16,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 2: Ôtômat hữu hạn & Ngôn ngữ hình thức",
                        title="Quiz Automata & Quy hoạch tuyến tính",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Mỗi Ôtômat hữu hạn không đơn định (NFA) đều có thể biến đổi thành một DFA tương đương nhận cùng ngôn ngữ.",
                                (
                                    "Đúng với mọi NFA",
                                    "Chỉ đúng khi không có chuyển dịch epsilon",
                                    "Sai vì DFA yếu hơn NFA",
                                    "Chỉ đúng với bảng chữ cái nhị phân",
                                ),
                                1,
                                "Theo định lý Rabin-Scott, DFA và NFA có sức mạnh biểu diễn tương đương nhau.",
                            ),
                            _sc(
                                "Trong bài toán Quy hoạch tuyến tính (LP), nghiệm tối ưu (nếu tồn tại và hữu hạn) luôn đạt được tại:",
                                (
                                    "Tâm của đa diện lồi",
                                    "Ít nhất một đỉnh (điểm cực biên) của miền chấp nhận",
                                    "Ngoài miền chấp nhận",
                                    "Điểm bất kỳ trên trục hoành",
                                ),
                                2,
                                "Định lý cơ bản của Quy hoạch tuyến tính đảm bảo nghiệm tối ưu nằm tại một đỉnh của đa diện.",
                            ),
                            _tf(
                                "Nếu f(x) và g(x) là các hàm lồi thì f(x) + g(x) cũng là một hàm lồi.",
                                True,
                                "Tổng không âm của các hàm lồi bảo toàn tính lồi.",
                            ),
                            _tf(
                                "Bài toán Quy hoạch nguyên (ILP) tổng quát có thể giải trong thời gian đa thức bằng thuật toán đơn hình thông thường.",
                                False,
                                "ILP là bài toán NP-hard; cần dùng phương pháp nhánh cận (Branch & Bound) hoặc mặt phẳng cắt.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Tài liệu tham khảo sách Convex Optimization & ILP",
                        body="Sinh viên tham khảo thêm sách của Boyd & Vandenberghe và tài liệu Chương 3 ILP đã đăng.",
                    ),
                ),
            ),
        ),
    ),
    # 10. MT2013 — Xác suất và Thống kê
    CourseSpec(
        course_code="MT2013",
        course_name="Xác suất và Thống kê",
        credits=Decimal("4.0"),
        description=(
            "Xác suất cổ điển, định lý Bayes, biến ngẫu nhiên rời rạc/liên tục, các phân phối thông dụng, "
            "ước lượng điểm, khoảng tin cậy, kiểm định giả thuyết thống kê và hồi quy tuyến tính."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Xác suất và Thống kê · L01",
                state="OPEN",
                join_code="PST261",
                join_code_enabled=True,
                learning_information="Sử dụng R hoặc Python (scipy.stats) cho Bài tập lớn phân tích dữ liệu.",
                topics=(
                    TopicSpec(
                        title="Chương 1–2: Xác suất cổ điển, Bayes & Biến ngẫu nhiên",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1–2: Xác suất có điều kiện & Công thức Bayes",
                            "Không gian mẫu, xác suất toàn phần, công thức Bayes, hàm phân phối tích lũy CDF, "
                            "kỳ vọng E[X] và phương sai Var(X).",
                            "Seeing Theory — Basic Probability",
                            "https://seeing-theory.brown.edu/basic-probability/index.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Các phân phối xác suất thông dụng",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Nhị thức, Poisson, Chuẩn & Student-t",
                            "Điều kiện áp dụng phân phối Nhị thức B(n, p), Poisson(lambda), phân phối Chuẩn N(mu, sigma^2) "
                            "và Định lý giới hạn trung tâm (CLT).",
                            "Seeing Theory — Probability Distributions",
                            "https://seeing-theory.brown.edu/probability-distributions/index.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 4: Ước lượng điểm & Khoảng tin cậy",
                        materials=_topic_materials(
                            "Tóm tắt Chương 4: MLE, Khoảng tin cậy cho Trung bình & Tỷ lệ",
                            "Ước lượng không chệch, phương pháp Hợp lý cực đại (MLE), xây dựng khoảng tin cậy 95%/99% "
                            "với phân phối Z (biết sigma) và Student-t (chưa biết sigma).",
                            "Seeing Theory — Frequentist Inference",
                            "https://seeing-theory.brown.edu/frequentist-inference/index.html",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 5: Kiểm định giả thuyết thống kê & Hồi quy",
                        materials=_topic_materials(
                            "Tóm tắt Chương 5: p-value, Sai lầm loại I/II & ANOVA",
                            "Thiết lập giả thuyết H0/H1, diễn giải p-value, kiểm định 1 mẫu/2 mẫu, Chi-bình phương "
                            "và hồi quy tuyến tính đơn.",
                            "Seeing Theory — Regression Analysis",
                            "https://seeing-theory.brown.edu/regression-analysis/index.html",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 4: Ước lượng điểm & Khoảng tin cậy",
                        title="Bài tập lớn XSTK: Phân tích thống kê & Khoảng tin cậy",
                        instructions=(
                            "Nhóm 2–4 sinh viên: chọn một tập dữ liệu thực tế (>= 500 quan sát), thực hiện "
                            "thống kê mô tả, ước lượng khoảng tin cậy 95%, kiểm định giả thuyết bằng R/Python và viết báo cáo."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=4,
                        weight=Decimal("25.00"),
                        open_offset_days=-2,
                        due_offset_days=19,
                        cutoff_offset_days=22,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 4: Ước lượng điểm & Khoảng tin cậy",
                        title="Quiz Biến ngẫu nhiên & Khoảng tin cậy",
                        duration_minutes=20,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Cho biến ngẫu nhiên X có phương sai Var(X) = 4. Giá trị của Var(3X + 5) bằng:",
                                ("12", "17", "36", "41"),
                                3,
                                "Var(aX + b) = a^2 * Var(X) = 9 * 4 = 36 (hằng số cộng không ảnh hưởng phương sai).",
                            ),
                            _sc(
                                "Khi kích thước mẫu n tăng gấp 4 lần (giữ nguyên độ tin cậy và độ lệch chuẩn), bề rộng khoảng tin cậy cho trung bình sẽ:",
                                ("Tăng 2 lần", "Giảm đi một nửa", "Giảm 4 lần", "Không đổi"),
                                2,
                                "Sai số biên tỷ lệ nghịch với sqrt(n), nên tăng n 4 lần làm bề rộng giảm 2 lần.",
                            ),
                            _tf(
                                "Khi bác bỏ giả thuyết H0 ở mức ý nghĩa alpha = 0.05 nếu p-value = 0.012, ta có bằng chứng thống kê chống lại H0.",
                                True,
                                "Vì p-value = 0.012 < alpha = 0.05 nên bác bỏ H0 ở mức ý nghĩa 5%.",
                            ),
                            _tf(
                                "Nếu hai biến ngẫu nhiên X và Y độc lập thì Cov(X, Y) = 0.",
                                True,
                                "Độc lập suy ra hiệp phương sai bằng 0 (nhưng chiều ngược lại không nhất thiết đúng).",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Tài liệu Chương 4: Ước lượng điểm & Khoảng tin cậy",
                        body="Slide bài giảng Chương 4 và bảng tra phân phối Z, Student-t đã được cập nhật.",
                    ),
                ),
            ),
        ),
    ),
    # 11. CO3027 — Thiết kế Giao diện & Trải nghiệm Người dùng
    CourseSpec(
        course_code="CO3027",
        course_name="Thiết kế Giao diện & Trải nghiệm Người dùng",
        credits=Decimal("3.0"),
        description=(
            "Quy trình thiết kế lấy con người làm trung tâm (Human-Centered Design): nghiên cứu người dùng, "
            "kiến trúc thông tin, Wireframe, Design System, khả năng tiếp cận (WCAG) và kiểm thử khả dụng trên Figma."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Thiết kế Giao diện & Trải nghiệm Người dùng · L01",
                state="OPEN",
                join_code="UXU261",
                join_code_enabled=True,
                learning_information=(
                    "Công cụ chính: Figma & FigJam. Đồ án thiết kế lại hoặc xây dựng hệ thống LMS."
                ),
                topics=(
                    TopicSpec(
                        title="Phần 1: Nghiên cứu người dùng, Persona & User Journey",
                        materials=_topic_materials(
                            "Tóm tắt Phần 1: Phỏng vấn người dùng & Empathy Map",
                            "Phương pháp nghiên cứu định tính/định lượng, xây dựng User Persona và lập bản đồ "
                            "hành trình trải nghiệm (User Journey Map) để phát hiện điểm nghẽn.",
                            "Nielsen Norman Group — UX Research",
                            "https://www.nngroup.com/articles/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 2: Kiến trúc thông tin, Wireframe & User Flow",
                        materials=_topic_materials(
                            "Tóm tắt Phần 2: Card Sorting, Sitemap & Lo-Fi Wireframe",
                            "Tổ chức luồng điều hướng rõ ràng, giảm tải nhận thức (Cognitive Load) và phác thảo "
                            "Wireframe nhanh trước khi thiết kế chi tiết.",
                            "Figma Learn — Wireframing",
                            "https://help.figma.com/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 3: Design System, Typography & WCAG",
                        materials=_topic_materials(
                            "Tóm tắt Phần 3: Token màu sắc, Tỷ lệ chữ & Tiêu chuẩn tương phản",
                            "Xây dựng Component Library, Spacing Scale (4px/8px), phân cấp thị giác (Visual Hierarchy) "
                            "và đảm bảo độ tương phản WCAG AA (>= 4.5:1 cho văn bản thường).",
                            "WebAIM Contrast Checker & WCAG",
                            "https://webaim.org/resources/contrastchecker/",
                        ),
                    ),
                    TopicSpec(
                        title="Phần 4: Prototyping trên Figma & Usability Testing",
                        materials=_topic_materials(
                            "Tóm tắt Phần 4: Interactive Prototype & Think-Aloud Testing",
                            "Tạo nguyên mẫu tương tác trên Figma, thiết kế kịch bản kiểm thử khả dụng (5 người dùng) "
                            "và tổng hợp điểm SUS (System Usability Scale).",
                            "Laws of UX",
                            "https://lawsofux.com/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Phần 4: Prototyping trên Figma & Usability Testing",
                        title="Đồ án UX/UI: Thiết kế hệ thống LMS trên Figma",
                        instructions=(
                            "Nhóm 2–4 sinh viên: thiết kế luồng giảng viên và sinh viên cho một hệ thống LMS trên Figma "
                            "(bao gồm Persona, User Flow, Design Tokens, Interactive Prototype và báo cáo Usability Test)."
                        ),
                        mode="GROUP",
                        min_group_size=2,
                        max_group_size=4,
                        weight=Decimal("40.00"),
                        open_offset_days=-2,
                        due_offset_days=21,
                        cutoff_offset_days=24,
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Hướng dẫn kích hoạt Figma Education cho sinh viên",
                        body="Các bạn dùng email trường để đăng ký gói Figma Education miễn phí phục vụ đồ án UX/UI.",
                    ),
                ),
            ),
        ),
    ),
    # 12. SP1031 — Triết học Mác – Lênin
    CourseSpec(
        course_code="SP1031",
        course_name="Triết học Mác – Lênin",
        credits=Decimal("3.0"),
        description=(
            "Trang bị thế giới quan duy vật biện chứng và phương pháp luận khoa học: "
            "vấn đề cơ bản của triết học, phép biện chứng duy vật và chủ nghĩa duy vật lịch sử."
        ),
        offerings=(
            OfferingSpec(
                semester="HK261",
                section_code="L01",
                title="Triết học Mác – Lênin · L01",
                state="OPEN",
                join_code="MLN261",
                join_code_enabled=True,
                learning_information=(
                    "Đánh giá gồm: Điểm danh & Quiz ôn tập (20%), Tiểu luận nhóm (30%), Thi cuối kỳ (50%)."
                ),
                topics=(
                    TopicSpec(
                        title="Chương 1: Triết học và vai trò của triết học",
                        materials=_topic_materials(
                            "Tóm tắt Chương 1: Vấn đề cơ bản của triết học",
                            "Hai mặt của vấn đề cơ bản (bản thể luận và nhận thức luận), đối lập giữa chủ nghĩa duy vật "
                            "và chủ nghĩa duy tâm, vai trò phương pháp luận trong nghiên cứu khoa học.",
                            "Tài liệu Lý luận Chính trị — Bộ GD&ĐT",
                            "https://moet.gov.vn/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 2: Chủ nghĩa duy vật biện chứng",
                        materials=_topic_materials(
                            "Tóm tắt Chương 2: Vật chất – Ý thức & 3 quy luật cơ bản",
                            "Định nghĩa vật chất của V.I. Lênin, nguồn gốc ý thức, hai nguyên lý phổ biến "
                            "và 3 quy luật: Lượng–Chất, Mâu thuẫn, Phủ định của phủ định.",
                            "Cổng thông tin Khoa học & Công nghệ",
                            "https://www.most.gov.vn/",
                        ),
                    ),
                    TopicSpec(
                        title="Chương 3: Chủ nghĩa duy vật lịch sử",
                        materials=_topic_materials(
                            "Tóm tắt Chương 3: Hình thái kinh tế – xã hội & Tồn tại xã hội",
                            "Quy luật quan hệ sản xuất phù hợp với trình độ phát triển của lực lượng sản xuất, "
                            "cơ sở hạ tầng – kiến trúc thượng tầng và vai trò của quần chúng nhân dân.",
                            "Thư viện Quốc gia Việt Nam",
                            "https://nlv.gov.vn/",
                        ),
                    ),
                ),
                assignments=(
                    AssignmentSpec(
                        topic_title="Chương 2: Chủ nghĩa duy vật biện chứng",
                        title="Tiểu luận nhóm: Vận dụng quy luật lượng – chất",
                        instructions=(
                            "Nhóm 4–6 sinh viên: viết tiểu luận (10–15 trang PDF) phân tích sự vận dụng quy luật "
                            "chuyển hóa từ những thay đổi về lượng dẫn đến thay đổi về chất trong học tập và công nghệ."
                        ),
                        mode="GROUP",
                        min_group_size=4,
                        max_group_size=6,
                        weight=Decimal("30.00"),
                        open_offset_days=-2,
                        due_offset_days=18,
                        cutoff_offset_days=21,
                    ),
                ),
                quizzes=(
                    QuizSpec(
                        topic_title="Chương 2: Chủ nghĩa duy vật biện chứng",
                        title="Quiz Ôn tập Chương 1–2",
                        duration_minutes=15,
                        release_policy="IMMEDIATE",
                        weight=Decimal("10.00"),
                        questions=(
                            _sc(
                                "Theo triết học Mác – Lênin, mặt thứ nhất của vấn đề cơ bản của triết học trả lời câu hỏi nào?",
                                (
                                    "Con người có nhận thức được thế giới hay không?",
                                    "Giữa vật chất và ý thức, cái nào có trước, cái nào quyết định cái nào?",
                                    "Xã hội phát triển qua những giai đoạn nào?",
                                    "Thực tiễn gồm những hình thức nào?",
                                ),
                                2,
                                "Mặt thứ nhất (bản thể luận) hỏi về quan hệ giữa vật chất và ý thức.",
                            ),
                            _sc(
                                "Quy luật nào chỉ ra nguồn gốc, động lực bên trong của sự vận động và phát triển?",
                                (
                                    "Quy luật lượng – chất",
                                    "Quy luật thống nhất và đấu tranh của các mặt đối lập",
                                    "Quy luật phủ định của phủ định",
                                    "Quy luật giá trị",
                                ),
                                2,
                                "Quy luật mâu thuẫn giải thích nguồn gốc và động lực của mọi sự phát triển.",
                            ),
                            _tf(
                                "Trong mối quan hệ giữa lực lượng sản xuất và quan hệ sản xuất, lực lượng sản xuất giữ vai trò quyết định.",
                                True,
                                "Trình độ của lực lượng sản xuất quyết định tính chất và hình thức của quan hệ sản xuất.",
                            ),
                            _tf(
                                "Phủ định biện chứng là sự xóa bỏ hoàn toàn cái cũ không kế thừa bất kỳ yếu tố nào.",
                                False,
                                "Phủ định biện chứng có tính khách quan và tính kế thừa các hạt nhân hợp lý của cái cũ.",
                            ),
                        ),
                    ),
                ),
                announcements=(
                    AnnouncementSpec(
                        title="Hướng dẫn làm tiểu luận nhóm môn Triết học Mác – Lênin",
                        body="Mỗi nhóm gồm 4–6 sinh viên, nộp bản PDF có mục lục và danh mục tài liệu tham khảo.",
                    ),
                ),
            ),
        ),
    ),
)


def _list_active_users(sql: Sql) -> list[dict[str, Any]]:
    return sql.all(
        """SELECT u.user_id, u.email, u.full_name, u.role,
                  COALESCE(i.can_create_course, 0) AS can_create_course
           FROM users AS u
           LEFT JOIN instructors AS i ON i.user_id = u.user_id
           WHERE u.status = 'ACTIVE'
           ORDER BY FIELD(u.role, 'ADMIN', 'INSTRUCTOR', 'STUDENT'), u.user_id"""
    )


def _resolve_instructor(sql: Sql, email: str | None) -> dict[str, Any]:
    if email:
        row = sql.one(
            """SELECT u.user_id, u.email, u.full_name, u.role, u.status,
                      COALESCE(i.can_create_course, 0) AS can_create_course
               FROM users AS u
               JOIN instructors AS i ON i.user_id = u.user_id
               WHERE u.email = %s""",
            email.strip(),
        )
        if not row or row["status"] != "ACTIVE" or row["role"] != "INSTRUCTOR":
            raise RuntimeError(f"Active INSTRUCTOR with email '{email}' was not found.")
        return row
    row = sql.one(
        """SELECT u.user_id, u.email, u.full_name, u.role,
                  COALESCE(i.can_create_course, 0) AS can_create_course
           FROM users AS u
           JOIN instructors AS i ON i.user_id = u.user_id
           WHERE u.status = 'ACTIVE' AND u.role = 'INSTRUCTOR'
           ORDER BY i.can_create_course DESC, u.user_id ASC
           LIMIT 1"""
    )
    if not row:
        raise RuntimeError("No active INSTRUCTOR found in database. Create an instructor first.")
    return row


def _resolve_co_instructors(
    sql: Sql, emails: list[str], primary_user_id: int
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[int] = {primary_user_id}
    for email in emails:
        row = sql.one(
            """SELECT u.user_id, u.email, u.full_name, u.role, u.status
               FROM users AS u
               JOIN instructors AS i ON i.user_id = u.user_id
               WHERE u.email = %s""",
            email.strip(),
        )
        if not row or row["status"] != "ACTIVE" or row["role"] != "INSTRUCTOR":
            raise RuntimeError(f"Active INSTRUCTOR with email '{email}' was not found.")
        if row["user_id"] not in seen:
            seen.add(row["user_id"])
            result.append(row)
    return result


def _resolve_students(
    sql: Sql, student_emails: list[str], enroll_all: bool
) -> list[dict[str, Any]]:
    if enroll_all:
        return sql.all(
            """SELECT u.user_id, u.email, u.full_name
               FROM users AS u
               JOIN students AS s ON s.user_id = u.user_id
               WHERE u.status = 'ACTIVE' AND u.role = 'STUDENT'
               ORDER BY u.user_id"""
        )
    result: list[dict[str, Any]] = []
    seen: set[int] = set()
    for email in student_emails:
        row = sql.one(
            """SELECT u.user_id, u.email, u.full_name, u.role, u.status
               FROM users AS u
               JOIN students AS s ON s.user_id = u.user_id
               WHERE u.email = %s""",
            email.strip(),
        )
        if not row or row["status"] != "ACTIVE" or row["role"] != "STUDENT":
            raise RuntimeError(f"Active STUDENT with email '{email}' was not found.")
        if row["user_id"] not in seen:
            seen.add(row["user_id"])
            result.append(row)
    return result


def _validate_specs() -> None:
    seen_codes: set[str] = set()
    seen_join_codes: set[str] = set()
    for course in DEMO_COURSES:
        assert course.course_code not in seen_codes, f"Duplicate course {course.course_code}"
        seen_codes.add(course.course_code)
        for off in course.offerings:
            if off.join_code is not None:
                assert off.join_code not in seen_join_codes, f"Duplicate join_code {off.join_code}"
                seen_join_codes.add(off.join_code)
            topic_titles = {t.title for t in off.topics}
            for asg in off.assignments:
                assert asg.topic_title in topic_titles, (
                    f"Missing topic '{asg.topic_title}' for assignment '{asg.title}'"
                )
            for quiz in off.quizzes:
                assert quiz.topic_title in topic_titles, (
                    f"Missing topic '{quiz.topic_title}' for quiz '{quiz.title}'"
                )
                assert len(quiz.questions) > 0, f"Quiz '{quiz.title}' has no questions"


class SeedStats:
    def __init__(self) -> None:
        self.created: dict[str, int] = {
            "courses": 0,
            "offerings": 0,
            "memberships": 0,
            "topics": 0,
            "materials": 0,
            "assignments": 0,
            "quizzes": 0,
            "questions": 0,
            "announcements": 0,
        }
        self.skipped: dict[str, int] = dict.fromkeys(self.created, 0)

    def inc_created(self, key: str, count: int = 1) -> None:
        self.created[key] += count

    def inc_skipped(self, key: str, count: int = 1) -> None:
        self.skipped[key] += count


def _dry_run_inspect(
    sql: Sql,
    instructor_id: int,
    co_instructors: list[dict[str, Any]],
    students: list[dict[str, Any]],
) -> SeedStats:
    stats = SeedStats()
    courses_repo = CourseRepository(sql)
    planned_student_courses: dict[int, set[str]] = {s["user_id"]: set() for s in students}
    for course_spec in DEMO_COURSES:
        course = courses_repo.find_course_by_code(course_spec.course_code)
        if course is None:
            stats.inc_created("courses")
        else:
            stats.inc_skipped("courses")

        for off_spec in course_spec.offerings:
            offering_id = (
                sql.scalar(
                    """SELECT offering_id FROM course_offerings
                       WHERE course_id=%s AND semester=%s AND section_code=%s""",
                    course.course_id,
                    off_spec.semester,
                    off_spec.section_code,
                )
                if course is not None
                else None
            )
            if offering_id is None:
                stats.inc_created("offerings")
                stats.inc_created("memberships")  # primary instructor
                stats.inc_created("memberships", len(co_instructors))
                if off_spec.state in ("OPEN", "ARCHIVED"):
                    for stu in students:
                        sid = stu["user_id"]
                        already_in_course = course_spec.course_code in planned_student_courses[
                            sid
                        ] or (
                            course is not None
                            and courses_repo.is_in_course(course_id=course.course_id, user_id=sid)
                        )
                        if not already_in_course:
                            planned_student_courses[sid].add(course_spec.course_code)
                            stats.inc_created("memberships")
                        else:
                            stats.inc_skipped("memberships")
                stats.inc_created("topics", len(off_spec.topics))
                stats.inc_created("materials", sum(len(t.materials) for t in off_spec.topics))
                stats.inc_created("assignments", len(off_spec.assignments))
                stats.inc_created("quizzes", len(off_spec.quizzes))
                stats.inc_created("questions", sum(len(q.questions) for q in off_spec.quizzes))
                stats.inc_created("announcements", len(off_spec.announcements))
                continue

            stats.inc_skipped("offerings")
            has_lead = sql.scalar(
                """SELECT 1 FROM course_memberships
                   WHERE offering_id=%s AND course_role='PRIMARY_INSTRUCTOR' AND status='ACTIVE'""",
                offering_id,
            )
            lead_member = courses_repo.find_membership(offering_id, instructor_id)
            if not has_lead and lead_member is None:
                stats.inc_created("memberships")
            else:
                stats.inc_skipped("memberships")

            for co in co_instructors:
                if courses_repo.find_membership(offering_id, co["user_id"]) is None:
                    stats.inc_created("memberships")
                else:
                    stats.inc_skipped("memberships")

            if off_spec.state in ("OPEN", "ARCHIVED"):
                for stu in students:
                    sid = stu["user_id"]
                    already_member = courses_repo.find_membership(offering_id, sid)
                    already_in_course = course_spec.course_code in planned_student_courses[sid] or (
                        course is not None
                        and courses_repo.is_in_course(course_id=course.course_id, user_id=sid)
                    )
                    if already_member is None and not already_in_course:
                        planned_student_courses[sid].add(course_spec.course_code)
                        stats.inc_created("memberships")
                    else:
                        stats.inc_skipped("memberships")

            for topic_spec in off_spec.topics:
                topic_id = sql.scalar(
                    "SELECT topic_id FROM topics WHERE offering_id=%s AND title=%s",
                    offering_id,
                    topic_spec.title,
                )
                if topic_id is None:
                    stats.inc_created("topics")
                    stats.inc_created("materials", len(topic_spec.materials))
                else:
                    stats.inc_skipped("topics")
                    for mat_spec in topic_spec.materials:
                        mat_id = sql.scalar(
                            "SELECT material_id FROM materials WHERE topic_id=%s AND title=%s",
                            topic_id,
                            mat_spec.title,
                        )
                        if mat_id is None:
                            stats.inc_created("materials")
                        else:
                            stats.inc_skipped("materials")

            for asg_spec in off_spec.assignments:
                asg_id = sql.scalar(
                    """SELECT activity_id FROM activities
                       WHERE offering_id=%s AND activity_type='ASSIGNMENT' AND title=%s""",
                    offering_id,
                    asg_spec.title,
                )
                if asg_id is None:
                    stats.inc_created("assignments")
                else:
                    stats.inc_skipped("assignments")

            for quiz_spec in off_spec.quizzes:
                quiz_id = sql.scalar(
                    """SELECT activity_id FROM activities
                       WHERE offering_id=%s AND activity_type='QUIZ' AND title=%s""",
                    offering_id,
                    quiz_spec.title,
                )
                if quiz_id is None:
                    stats.inc_created("quizzes")
                    stats.inc_created("questions", len(quiz_spec.questions))
                else:
                    stats.inc_skipped("quizzes")
                    stats.inc_skipped("questions", len(quiz_spec.questions))

            for ann_spec in off_spec.announcements:
                ann_id = sql.scalar(
                    "SELECT announcement_id FROM announcements WHERE offering_id=%s AND title=%s",
                    offering_id,
                    ann_spec.title,
                )
                if ann_id is None:
                    stats.inc_created("announcements")
                else:
                    stats.inc_skipped("announcements")
    return stats


def _seed_offering(
    sql: Sql,
    *,
    course_id: int,
    off_spec: OfferingSpec,
    instructor_id: int,
    co_instructors: list[dict[str, Any]],
    students: list[dict[str, Any]],
    now_utc: datetime,
    stats: SeedStats,
) -> None:
    courses_repo = CourseRepository(sql)
    content_repo = ContentRepository(sql)
    assess_repo = AssessmentRepository(sql)
    quiz_repo = QuizRepository(sql)
    notif_repo = NotificationRepository(sql)

    offering_id = sql.scalar(
        """SELECT offering_id FROM course_offerings
           WHERE course_id=%s AND semester=%s AND section_code=%s""",
        course_id,
        off_spec.semester,
        off_spec.section_code,
    )
    if offering_id is None:
        offering = courses_repo.insert_offering(
            course_id=course_id,
            semester=off_spec.semester,
            section_code=off_spec.section_code,
            title=off_spec.title,
            created_by=instructor_id,
        )
        offering_id = offering.offering_id
        join_code = off_spec.join_code
        join_enabled = off_spec.join_code_enabled and off_spec.state == "OPEN"
        if join_code is not None:
            taken = sql.scalar(
                "SELECT offering_id FROM course_offerings WHERE join_code=%s AND offering_id<>%s",
                join_code,
                offering_id,
            )
            if taken is not None:
                print(
                    f"WARNING: join_code {join_code} already in use by offering {taken}; leaving unset.",
                    file=sys.stderr,
                )
                join_code = None
                join_enabled = False
        sql.execute(
            """UPDATE course_offerings
               SET state=%s,
                   join_code=%s,
                   join_code_enabled=%s,
                   learning_information=%s,
                   archived_at=CASE WHEN %s='ARCHIVED' THEN UTC_TIMESTAMP(6) ELSE NULL END
               WHERE offering_id=%s""",
            off_spec.state,
            join_code,
            1 if join_enabled else 0,
            off_spec.learning_information,
            off_spec.state,
            offering_id,
        )
        stats.inc_created("offerings")
    else:
        stats.inc_skipped("offerings")

    # Memberships: Primary instructor, co-instructors, students.
    has_lead = sql.scalar(
        """SELECT 1 FROM course_memberships
           WHERE offering_id=%s AND course_role='PRIMARY_INSTRUCTOR' AND status='ACTIVE'""",
        offering_id,
    )
    if not has_lead and courses_repo.find_membership(offering_id, instructor_id) is None:
        courses_repo.insert_membership(
            offering_id=offering_id,
            user_id=instructor_id,
            course_role=CourseRole.PRIMARY_INSTRUCTOR,
        )
        stats.inc_created("memberships")
    else:
        stats.inc_skipped("memberships")

    for co in co_instructors:
        if courses_repo.find_membership(offering_id, co["user_id"]) is None:
            courses_repo.insert_membership(
                offering_id=offering_id,
                user_id=co["user_id"],
                course_role=CourseRole.CO_INSTRUCTOR,
            )
            stats.inc_created("memberships")
        else:
            stats.inc_skipped("memberships")

    if off_spec.state in ("OPEN", "ARCHIVED"):
        for stu in students:
            already_member = courses_repo.find_membership(offering_id, stu["user_id"]) is not None
            already_in_course = courses_repo.is_in_course(
                course_id=course_id, user_id=stu["user_id"]
            )
            if not already_member and not already_in_course:
                courses_repo.insert_membership(
                    offering_id=offering_id,
                    user_id=stu["user_id"],
                    course_role=CourseRole.STUDENT,
                )
                stats.inc_created("memberships")
            else:
                stats.inc_skipped("memberships")

    # Topics & Materials
    topic_ids: dict[str, int] = {}
    for topic_spec in off_spec.topics:
        topic_id = sql.scalar(
            "SELECT topic_id FROM topics WHERE offering_id=%s AND title=%s",
            offering_id,
            topic_spec.title,
        )
        if topic_id is None:
            pos = content_repo.next_topic_position(offering_id)
            topic = content_repo.insert_topic(
                offering_id=offering_id, title=topic_spec.title, position=pos
            )
            topic_id = topic.topic_id
            stats.inc_created("topics")
        else:
            stats.inc_skipped("topics")
        topic_ids[topic_spec.title] = topic_id

        for mat_spec in topic_spec.materials:
            existing_mat = sql.scalar(
                "SELECT material_id FROM materials WHERE topic_id=%s AND title=%s",
                topic_id,
                mat_spec.title,
            )
            if existing_mat is None:
                content_repo.insert_material(
                    data={
                        "topicId": topic_id,
                        "kind": mat_spec.kind,
                        "title": mat_spec.title,
                        "status": mat_spec.status,
                        "mandatory": mat_spec.mandatory,
                        "body": mat_spec.body,
                        "externalUrl": mat_spec.external_url,
                    }
                )
                stats.inc_created("materials")
            else:
                stats.inc_skipped("materials")

    # Assignments
    for asg_spec in off_spec.assignments:
        existing_asg = sql.scalar(
            """SELECT activity_id FROM activities
               WHERE offering_id=%s AND activity_type='ASSIGNMENT' AND title=%s""",
            offering_id,
            asg_spec.title,
        )
        if existing_asg is None:
            assess_repo.insert_assignment(
                offering_id=offering_id,
                data={
                    "topicId": topic_ids[asg_spec.topic_title],
                    "mode": asg_spec.mode,
                    "minGroupSize": asg_spec.min_group_size,
                    "maxGroupSize": asg_spec.max_group_size,
                    "title": asg_spec.title,
                    "maxScore": asg_spec.max_score,
                    "weight": asg_spec.weight,
                    "mandatory": asg_spec.mandatory,
                    "status": asg_spec.status,
                    "instructions": asg_spec.instructions,
                    "openAt": now_utc + timedelta(days=asg_spec.open_offset_days),
                    "dueAt": now_utc + timedelta(days=asg_spec.due_offset_days),
                    "cutoffAt": now_utc + timedelta(days=asg_spec.cutoff_offset_days),
                },
            )
            stats.inc_created("assignments")
        else:
            stats.inc_skipped("assignments")

    # Quizzes (insert questions, distribute equal points, freeze snapshot, mark published)
    for quiz_spec in off_spec.quizzes:
        existing_quiz = sql.scalar(
            """SELECT activity_id FROM activities
               WHERE offering_id=%s AND activity_type='QUIZ' AND title=%s""",
            offering_id,
            quiz_spec.title,
        )
        if existing_quiz is None:
            open_at = (now_utc + timedelta(days=quiz_spec.open_offset_days)).replace(tzinfo=None)
            close_at = (now_utc + timedelta(days=quiz_spec.close_offset_days)).replace(tzinfo=None)
            quiz_id = quiz_repo.insert_quiz(
                offering_id=offering_id,
                data={
                    "topicId": topic_ids[quiz_spec.topic_title],
                    "title": quiz_spec.title,
                    "totalPoints": quiz_spec.total_points,
                    "weight": quiz_spec.weight,
                    "openAt": open_at,
                    "closeAt": close_at,
                    "durationMinutes": quiz_spec.duration_minutes,
                    "maxAttempts": quiz_spec.max_attempts,
                    "gradingMethod": quiz_spec.grading_method,
                    "releasePolicy": quiz_spec.release_policy,
                    "mandatory": quiz_spec.mandatory,
                },
            )
            bank_id = quiz_repo.bank_id(offering_id)
            per_q = (quiz_spec.total_points / Decimal(len(quiz_spec.questions))).quantize(
                Decimal("0.01")
            )
            for q_spec in quiz_spec.questions:
                q_id = quiz_repo.insert_question(
                    bank_id=bank_id,
                    data={
                        "type": q_spec.qtype,
                        "text": q_spec.text,
                        "options": list(q_spec.options),
                        "correctOption": q_spec.correct_option,
                        "correctAnswer": q_spec.correct_answer,
                        "explanation": q_spec.explanation,
                    },
                )
                quiz_repo.add_to_quiz(quiz_id, q_id)
                quiz_repo.set_points(quiz_id, q_id, per_q, custom=False)
                stats.inc_created("questions")
            quiz_repo.set_quiz_total(quiz_id, per_q * Decimal(len(quiz_spec.questions)))
            quiz_repo.freeze(quiz_id, quiz_repo.questions(quiz_id))
            quiz_repo.mark_published(quiz_id)
            stats.inc_created("quizzes")
        else:
            stats.inc_skipped("quizzes")
            stats.inc_skipped("questions", len(quiz_spec.questions))

    # Announcements
    for ann_spec in off_spec.announcements:
        existing_ann = sql.scalar(
            "SELECT announcement_id FROM announcements WHERE offering_id=%s AND title=%s",
            offering_id,
            ann_spec.title,
        )
        if existing_ann is None:
            notif_repo.insert_announcement(
                offering_id=offering_id,
                author_id=instructor_id,
                title=ann_spec.title,
                body=ann_spec.body,
            )
            stats.inc_created("announcements")
        else:
            stats.inc_skipped("announcements")


def run(args: argparse.Namespace) -> int:
    _validate_specs()
    settings = Settings()
    database = MySQLDatabase(settings)

    if args.list_users:
        with database.transaction() as connection:
            users = _list_active_users(Sql(connection))
        if not users:
            print("No active users found.")
            return 0
        for u in users:
            extra = (
                " (can_create_course)"
                if u["role"] == "INSTRUCTOR" and u["can_create_course"]
                else ""
            )
            print(f"{u['user_id']:>4}  {u['role']:<10}  {u['email']:<32}  {u['full_name']}{extra}")
        return 0

    with database.transaction() as connection:
        sql = Sql(connection)
        instructor = _resolve_instructor(sql, args.instructor_email)
        co_instructors = _resolve_co_instructors(
            sql, args.co_instructor_email, instructor["user_id"]
        )
        students = _resolve_students(sql, args.student_email, args.enroll_all_students)

        print(
            f"Primary instructor: {instructor['email']} (id={instructor['user_id']}, "
            f"name={instructor['full_name']})"
        )
        if co_instructors:
            print(
                "Co-instructors: "
                + ", ".join(f"{c['email']} (id={c['user_id']})" for c in co_instructors)
            )
        print(f"Students to enroll (OPEN/ARCHIVED, once per course): {len(students)}")

        if args.dry_run:
            stats = _dry_run_inspect(sql, instructor["user_id"], co_instructors, students)
            print("DRY RUN (no database changes written):")
            for key in stats.created:
                print(f"  {key:<14} create={stats.created[key]:>4}  skip={stats.skipped[key]:>4}")
            return 0

    # Perform writes per course in transactions so each course commits atomically.
    now_utc = datetime.now(UTC)
    total_stats = SeedStats()
    for course_spec in DEMO_COURSES:
        with database.transaction() as connection:
            sql = Sql(connection)
            courses_repo = CourseRepository(sql)
            course = courses_repo.find_course_by_code(course_spec.course_code)
            if course is None:
                course = courses_repo.insert_course(
                    course_code=course_spec.course_code,
                    course_name=course_spec.course_name,
                    credits=course_spec.credits,
                    description=course_spec.description,
                )
                total_stats.inc_created("courses")
            else:
                total_stats.inc_skipped("courses")

            for off_spec in course_spec.offerings:
                _seed_offering(
                    sql,
                    course_id=course.course_id,
                    off_spec=off_spec,
                    instructor_id=instructor["user_id"],
                    co_instructors=co_instructors,
                    students=students,
                    now_utc=now_utc,
                    stats=total_stats,
                )

    print("Demo course seeding completed:")
    for key in total_stats.created:
        print(
            f"  {key:<14} created={total_stats.created[key]:>4}  skipped={total_stats.skipped[key]:>4}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Idempotently seed demo courses, sections, topics, materials, assignments, quizzes, and announcements."
    )
    parser.add_argument(
        "--list-users",
        action="store_true",
        help="List active users in the database and exit without modifying anything.",
    )
    parser.add_argument(
        "--instructor-email",
        help="Email of the active INSTRUCTOR to assign as primary instructor/creator (defaults to first active instructor).",
    )
    parser.add_argument(
        "--co-instructor-email",
        action="append",
        default=[],
        help="Email of an active INSTRUCTOR to add as CO_INSTRUCTOR (repeatable).",
    )
    parser.add_argument(
        "--student-email",
        action="append",
        default=[],
        help="Email of an active STUDENT to enroll in seeded courses (repeatable).",
    )
    parser.add_argument(
        "--enroll-all-students",
        action="store_true",
        help="Enroll all active STUDENT users into seeded OPEN/ARCHIVED courses (once per course).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect the database read-only and print planned creates/skips without mutating anything.",
    )
    return parser


if __name__ == "__main__":
    try:
        sys.exit(run(build_parser().parse_args()))
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
