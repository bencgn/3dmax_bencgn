# -*- coding: utf-8 -*-
"""
TreeLayoutTool - 3ds Max 2025 (Python 3 / pymxs / PySide6)  -  v1.1
-------------------------------------------------------------------
FIX v1.1:
  - Bam LAYOUT KHONG con tu dong xoa cac cay da rai truoc do.
    (Truoc day no xoa theo handle + quet ten prefix toan scene, nen cuc
     mesh vua Attach - von giu lai handle & ten cua node dau tien - bi
     xoa mat.)
  - Them nut KEEP: chot batch hien tai, tool "quen" chung di hoan toan.
  - Nut CLEAR LAST: chi xoa dung batch vua rai (undo nhanh mot lan rai).
  - Nut DELETE ALL: quet theo prefix, co hop thoai xac nhan.

Cach chay:
  Scripting > Run Script... > chon file TreeLayoutTool.py
"""

import random
import pymxs
from pymxs import runtime as rt

from PySide6 import QtWidgets, QtCore

try:
    from qtmax import GetQMaxMainWindow
    _MAX_PARENT = GetQMaxMainWindow()
except Exception:
    _MAX_PARENT = None

PREFIX = "TreeLayout_"    # ten cay moi rai ra (chua chot)
KEPT_PREFIX = "Tree_"     # ten sau khi bam KEEP - tool khong dung toi nua


class TreeLayoutTool(QtWidgets.QDialog):
    _instance = None

    def __init__(self, parent=_MAX_PARENT):
        super().__init__(parent)
        self.setWindowTitle("Tree Layout Tool - v1.1")
        self.setMinimumWidth(300)

        self.tree_handles = []      # anim handle cua cac cay goc
        self.spline_handle = None   # anim handle cua spline
        self.created_handles = []   # handle cua batch VUA rai (chua chot)

        self._build_ui()

    # ---------------------------------------------------------------- UI
    STYLESHEET = """
    QDialog { background-color: #3c3c3c; }
    QLabel, QCheckBox { color: #dddddd; font-size: 12px; }
    QCheckBox { spacing: 4px; }
    QSpinBox, QDoubleSpinBox {
        background-color: #2b2b2b; color: white;
        border: 1px solid #666; border-radius: 3px;
        padding: 2px 4px; min-height: 18px; font-size: 12px;
    }
    QPushButton {
        background-color: #545454; color: white;
        border: 1px solid #6a6a6a; border-radius: 3px;
        padding: 3px 6px; min-height: 18px; font-size: 12px;
    }
    QPushButton:hover { background-color: #656565; }
    QPushButton:pressed { background-color: #454545; }
    QPushButton#btnLayout { background-color: #2e7d32; font-weight: bold; }
    QPushButton#btnLayout:hover { background-color: #388e3c; }
    QPushButton#btnKeep { background-color: #2b4a6b; color: #cfe6ff; }
    QPushButton#btnKeep:hover { background-color: #35597f; }
    QPushButton#btnClear { background-color: #4a4430; color: #e8d9a0; }
    QPushButton#btnClear:hover { background-color: #5a533a; }
    QPushButton#btnDelete { background-color: #5a3030; color: #ffb0b0; }
    QPushButton#btnDelete:hover { background-color: #6e3838; }
    QLabel#status { color: #8fdf8f; font-size: 11px; }
    """

    def _build_ui(self):
        self.setStyleSheet(self.STYLESHEET)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(4)
        layout.setContentsMargins(8, 8, 8, 8)

        # One compact row per input; full names remain available on hover.
        for button_attr, label_attr, caption, hint, tooltip in (
            ("btn_pick_trees", "lbl_trees", "Lấy cây", "Chưa chọn cây", "Lấy các cây đang chọn trong scene."),
            ("btn_pick_spline", "lbl_spline", "Pick spline", "Chưa chọn spline", "Chọn spline trong viewport để rải cây theo các knot."),
        ):
            row = QtWidgets.QHBoxLayout()
            row.setSpacing(6)
            button = QtWidgets.QPushButton(caption)
            button.setFixedWidth(88)
            button.setToolTip(tooltip)
            label = QtWidgets.QLabel(hint)
            label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
            setattr(self, button_attr, button)
            setattr(self, label_attr, label)
            row.addWidget(button)
            row.addWidget(label, 1)
            layout.addLayout(row)

        self.chk_rot = QtWidgets.QCheckBox("Xoay Z ngẫu nhiên (0–360°)")
        self.chk_rot.setChecked(True)
        layout.addWidget(self.chk_rot)

        scale = QtWidgets.QHBoxLayout()
        scale.setSpacing(4)
        scale.addWidget(QtWidgets.QLabel("Scale"))
        self.spn_scale_min = QtWidgets.QDoubleSpinBox()
        self.spn_scale_max = QtWidgets.QDoubleSpinBox()
        for spin, hint in ((self.spn_scale_min, "Scale nhỏ nhất"), (self.spn_scale_max, "Scale lớn nhất")):
            spin.setRange(0.01, 100.0)
            spin.setValue(1.0)
            spin.setSingleStep(0.05)
            spin.setToolTip(hint)
        scale.addWidget(self.spn_scale_min, 1)
        scale.addWidget(QtWidgets.QLabel("–"))
        scale.addWidget(self.spn_scale_max, 1)
        layout.addLayout(scale)

        seed = QtWidgets.QHBoxLayout()
        seed.setSpacing(4)
        seed.addWidget(QtWidgets.QLabel("Seed"))
        self.spn_seed = QtWidgets.QSpinBox()
        self.spn_seed.setRange(0, 999999)
        self.spn_seed.setValue(12345)
        self.chk_auto_seed = QtWidgets.QCheckBox("Tự đổi")
        self.chk_auto_seed.setChecked(True)
        self.chk_auto_seed.setToolTip("Tự đổi seed mỗi lần bấm LAYOUT.")
        seed.addWidget(self.spn_seed, 1)
        seed.addWidget(self.chk_auto_seed)
        layout.addLayout(seed)

        actions = QtWidgets.QGridLayout()
        actions.setSpacing(4)
        for attr, caption, name, row, col, hint in (
            ("btn_layout", "LAYOUT", "btnLayout", 0, 0, "Rải thêm một lượt cây theo spline."),
            ("btn_keep", "KEEP", "btnKeep", 0, 1, "Chốt lượt vừa rải; đổi tên và bỏ theo dõi."),
            ("btn_clear", "CLEAR LAST", "btnClear", 1, 0, "Xóa lượt vừa rải chưa chốt."),
            ("btn_delete", "DELETE ALL", "btnDelete", 1, 1, "Xóa các object tên TreeLayout_...; có xác nhận."),
        ):
            button = QtWidgets.QPushButton(caption)
            button.setObjectName(name)
            button.setToolTip(hint)
            button.setCursor(QtCore.Qt.PointingHandCursor)
            setattr(self, attr, button)
            actions.addWidget(button, row, col)
        actions.setColumnStretch(0, 1)
        actions.setColumnStretch(1, 1)
        layout.addLayout(actions)

        self.lbl_status = QtWidgets.QLabel("Sẵn sàng.")
        self.lbl_status.setObjectName("status")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setMinimumHeight(30)
        self.lbl_status.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        layout.addWidget(self.lbl_status)

        self.btn_pick_trees.clicked.connect(self.pick_trees)
        self.btn_pick_spline.clicked.connect(self.pick_spline)
        self.btn_layout.clicked.connect(self.do_layout)
        self.btn_keep.clicked.connect(self.keep_layout)
        self.btn_clear.clicked.connect(self.clear_last)
        self.btn_delete.clicked.connect(self.delete_all)
        self.resize(300, self.sizeHint().height())

    # ---------------------------------------------------------- helpers
    @staticmethod
    def _node_from_handle(handle):
        node = rt.maxOps.getNodeByHandle(handle)
        if node is None or not rt.isValidNode(node):
            return None
        return node

    def _get_tree_nodes(self):
        nodes = []
        for h in self.tree_handles:
            n = self._node_from_handle(h)
            if n is not None:
                nodes.append(n)
        return nodes

    def _set_status(self, text, color="#8fdf8f"):
        self.lbl_status.setText(text)
        self.lbl_status.setToolTip(text)
        self.lbl_status.setStyleSheet("color:%s;" % color)

    # ------------------------------------------------------------ picks
    def pick_trees(self):
        sel = list(rt.selection)
        geo = [n for n in sel if rt.superClassOf(n) == rt.GeometryClass]
        if not geo:
            self.lbl_trees.setText("Selection khong co doi tuong geometry nao!")
            self.lbl_trees.setStyleSheet("color:#ff8080;")
            return
        self.tree_handles = [n.inode.handle for n in geo]
        names = ", ".join(n.name for n in geo[:4])
        more = " ... (+%d)" % (len(geo) - 4) if len(geo) > 4 else ""
        self.lbl_trees.setText("%d cay: %s%s" % (len(geo), names, more))
        self.lbl_trees.setToolTip("\n".join(n.name for n in geo))
        self.lbl_trees.setStyleSheet("color:#7fbf7f;")
        self._set_status("Da luu danh sach cay.")

    def pick_spline(self):
        self._set_status("Click vao spline trong viewport...", "#f0c060")
        QtWidgets.QApplication.processEvents()

        filter_fn = rt.execute("fn _tl_shapeFilter o = (superClassOf o == shape)")
        picked = rt.pickObject(message="Pick spline layout", filter=filter_fn)

        if picked is None or not rt.isValidNode(picked):
            self._set_status("Huy pick spline.", "#f0c060")
            return

        self.spline_handle = picked.inode.handle
        n_splines = rt.numSplines(picked)
        total_knots = sum(rt.numKnots(picked, s) for s in range(1, n_splines + 1))
        self.lbl_spline.setText("%s  (%d spline, %d knot)"
                                % (picked.name, n_splines, total_knots))
        self.lbl_spline.setToolTip(self.lbl_spline.text())
        self.lbl_spline.setStyleSheet("color:#7fbf7f;")
        self._set_status("Da chon spline.")

    # ----------------------------------------------------------- layout
    def do_layout(self):
        trees = self._get_tree_nodes()
        spline = self._node_from_handle(self.spline_handle) if self.spline_handle else None

        if not trees:
            self._set_status("Chua chon cay! (buoc 1)", "#ff8080")
            return
        if spline is None:
            self._set_status("Chua chon spline! (buoc 2)", "#ff8080")
            return

        # >>> KHONG xoa gi ca. Moi lan Layout la mot batch moc them vao scene.
        #     Batch cu (neu chua KEEP) chi bi bo theo doi, khong bi xoa.
        if self.created_handles:
            self.created_handles = []

        if self.chk_auto_seed.isChecked():
            new_seed = random.randint(0, 999999)
            self.spn_seed.blockSignals(True)
            self.spn_seed.setValue(new_seed)
            self.spn_seed.blockSignals(False)

        rng = random.Random(self.spn_seed.value())
        s_min = min(self.spn_scale_min.value(), self.spn_scale_max.value())
        s_max = max(self.spn_scale_min.value(), self.spn_scale_max.value())

        created = 0
        with pymxs.undo(True, "TreeLayout"):
            rt.disableSceneRedraw()
            try:
                n_splines = rt.numSplines(spline)
                for s in range(1, n_splines + 1):
                    n_knots = rt.numKnots(spline, s)
                    for k in range(1, n_knots + 1):
                        pos = rt.getKnotPoint(spline, s, k)  # world space

                        src = rng.choice(trees)
                        inst = rt.instance(src)
                        inst.name = rt.uniqueName(PREFIX + src.name + "_")
                        inst.position = pos

                        if self.chk_rot.isChecked():
                            rt.rotate(inst, rt.eulerAngles(0, 0, rng.uniform(0.0, 360.0)))

                        if abs(s_max - s_min) > 1e-6 or abs(s_min - 1.0) > 1e-6:
                            sc = rng.uniform(s_min, s_max)
                            inst.scale = rt.Point3(sc, sc, sc)

                        self.created_handles.append(inst.inode.handle)
                        created += 1
            finally:
                rt.enableSceneRedraw()
                rt.redrawViews()

        self._set_status("Da rai %d cay. Bam KEEP de chot, hoac CLEAR LAST de rai lai."
                         % created)

    # ------------------------------------------------------------- keep
    def keep_layout(self):
        """Chot batch hien tai: doi ten sang KEPT_PREFIX + bo theo doi."""
        if not self.created_handles:
            self._set_status("Khong co batch nao dang theo doi.", "#f0c060")
            return

        n_ok = 0
        with pymxs.undo(True, "KeepTreeLayout"):
            for h in self.created_handles:
                n = self._node_from_handle(h)
                if n is not None:
                    if n.name.startswith(PREFIX):
                        n.name = rt.uniqueName(KEPT_PREFIX + n.name[len(PREFIX):])
                    n_ok += 1
        self.created_handles = []
        self._set_status("Da chot %d cay - tool khong dung toi chung nua." % n_ok)

    # ------------------------------------------------------------ clear
    def clear_last(self):
        """Chi xoa dung batch vua rai (chua KEEP)."""
        handles = list(self.created_handles)
        self.created_handles = []
        if not handles:
            self._set_status("Khong co batch nao de xoa.", "#f0c060")
            return

        count = 0
        with pymxs.undo(True, "ClearLastTreeLayout"):
            for h in handles:
                n = self._node_from_handle(h)
                # chi xoa neu ten van con prefix -> tranh xoa nham node da
                # bi Attach / doi ten thu cong
                if n is not None and n.name.startswith(PREFIX):
                    rt.delete(n)
                    count += 1
        rt.redrawViews()
        self._set_status("Da xoa %d cay cua batch vua roi." % count)

    # ----------------------------------------------------------- delete
    def delete_all(self):
        """Quet toan scene theo PREFIX - co xac nhan."""
        leftovers = [n for n in rt.objects if n.name.startswith(PREFIX)]
        if not leftovers:
            self.created_handles = []
            self._set_status("Khong tim thay object nao ten '%s...'." % PREFIX, "#f0c060")
            return

        ans = QtWidgets.QMessageBox.question(
            self, "Xac nhan xoa",
            "Se xoa %d object co ten bat dau bang '%s'.\n\n"
            "Luu y: cuc mesh da Attach ma van giu ten cu cung se bi xoa.\n"
            "Tiep tuc?" % (len(leftovers), PREFIX),
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        if ans != QtWidgets.QMessageBox.Yes:
            self._set_status("Da huy.", "#f0c060")
            return

        count = 0
        with pymxs.undo(True, "DeleteAllTreeLayout"):
            for n in leftovers:
                if rt.isValidNode(n):
                    rt.delete(n)
                    count += 1
        self.created_handles = []
        rt.redrawViews()
        self._set_status("Da xoa %d cay layout." % count)


# --------------------------------------------------------------- run
def show_tool():
    if TreeLayoutTool._instance is not None:
        try:
            TreeLayoutTool._instance.close()
            TreeLayoutTool._instance.deleteLater()
        except Exception:
            pass
    TreeLayoutTool._instance = TreeLayoutTool()
    TreeLayoutTool._instance.show()


show_tool()
