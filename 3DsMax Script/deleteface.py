"""
Delete Face by Normal Direction
This script deletes faces based on their normal direction along specified axes (X, Y, Z)
"""

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    try:
        from PySide6 import QtWidgets, QtCore, QtGui
    except ImportError:
        print("Error: Could not load PySide2 or PySide6. Please ensure you are running this in a 3ds Max environment with Python support.")
        raise

from pymxs import runtime as rt

class DeleteFaceByNormalUI(QtWidgets.QDialog):
    def __init__(self, parent=None):
        if parent is None:
            from qtmax import GetQMaxMainWindow
            parent = GetQMaxMainWindow()
        super(DeleteFaceByNormalUI, self).__init__(parent)
        self.setWindowTitle("Delete Face by Normal Direction")
        self.setMinimumWidth(300)
        
        self.init_ui()
        
    def init_ui(self):
        self.setStyleSheet("""
            QDialog { background-color: #3c3c3c; }
            QLabel, QCheckBox, QRadioButton { color: #dddddd; font-size: 12px; }
            QCheckBox, QRadioButton { spacing: 4px; }
            QPushButton {
                background-color: #545454; color: white;
                border: 1px solid #6a6a6a; border-radius: 3px;
                padding: 3px 6px; min-height: 18px;
            }
            QPushButton:hover { background-color: #656565; }
            QDoubleSpinBox {
                background-color: #2b2b2b; color: white;
                border: 1px solid #666; border-radius: 3px;
                padding: 2px 4px; min-height: 18px;
            }
        """)
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        axis_layout = QtWidgets.QHBoxLayout()
        axis_layout.setSpacing(12)
        axis_layout.addWidget(QtWidgets.QLabel("Axis"))
        self.check_x = QtWidgets.QCheckBox("X")
        self.check_y = QtWidgets.QCheckBox("Y")
        self.check_z = QtWidgets.QCheckBox("Z")
        self.check_y.setChecked(True)
        for axis, checkbox in (("X", self.check_x), ("Y", self.check_y), ("Z", self.check_z)):
            checkbox.setToolTip("Match face normals aligned with the %s axis." % axis)
            axis_layout.addWidget(checkbox)
        axis_layout.addStretch()
        main_layout.addLayout(axis_layout)

        tolerance_layout = QtWidgets.QHBoxLayout()
        tolerance_layout.addWidget(QtWidgets.QLabel("Tolerance"))
        self.tolerance_spinbox = QtWidgets.QDoubleSpinBox()
        self.tolerance_spinbox.setRange(0.0, 90.0)
        self.tolerance_spinbox.setValue(10.0)
        self.tolerance_spinbox.setSuffix("°")
        self.tolerance_spinbox.setToolTip("Angle tolerance for face normal alignment (0–90 degrees).")
        tolerance_layout.addWidget(self.tolerance_spinbox, 1)
        main_layout.addLayout(tolerance_layout)

        direction_layout = QtWidgets.QHBoxLayout()
        direction_layout.setSpacing(10)
        direction_layout.addWidget(QtWidgets.QLabel("Direction"))
        self.radio_positive = QtWidgets.QRadioButton("+")
        self.radio_negative = QtWidgets.QRadioButton("−")
        self.radio_both = QtWidgets.QRadioButton("Both")
        self.direction_buttons = QtWidgets.QButtonGroup(self)
        for button, hint in (
            (self.radio_positive, "Positive direction (+X, +Y, +Z)."),
            (self.radio_negative, "Negative direction (−X, −Y, −Z)."),
            (self.radio_both, "Match both positive and negative directions."),
        ):
            button.setToolTip(hint)
            self.direction_buttons.addButton(button)
            direction_layout.addWidget(button)
        self.radio_both.setChecked(True)
        direction_layout.addStretch()
        main_layout.addLayout(direction_layout)

        button_layout = QtWidgets.QHBoxLayout()
        button_layout.setSpacing(4)
        self.preview_btn = QtWidgets.QPushButton("Preview")
        self.preview_btn.setToolTip("Select faces that match the current settings.")
        self.preview_btn.clicked.connect(self.preview_faces)
        self.delete_btn = QtWidgets.QPushButton("Delete Faces")
        self.delete_btn.setStyleSheet("background-color: #a83e3a; color: white; font-weight: bold;")
        self.delete_btn.setToolTip("Delete matching faces after confirmation.")
        self.delete_btn.clicked.connect(self.delete_faces)
        self.close_btn = QtWidgets.QPushButton("Close")
        self.close_btn.clicked.connect(self.close)
        for button in (self.preview_btn, self.delete_btn, self.close_btn):
            button.setAutoDefault(False)
            button_layout.addWidget(button)
        main_layout.addLayout(button_layout)

        self.info_label = QtWidgets.QLabel("")
        self.info_label.setStyleSheet("color: #8fc5ee; font-size: 11px;")
        self.info_label.setWordWrap(True)
        self.info_label.setMinimumHeight(28)
        self.info_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Preferred)
        main_layout.addWidget(self.info_label)
        self.resize(300, self.sizeHint().height())

    def get_selected_axes(self):
        """Return list of selected axes"""
        axes = []
        if self.check_x.isChecked():
            axes.append('x')
        if self.check_y.isChecked():
            axes.append('y')
        if self.check_z.isChecked():
            axes.append('z')
        return axes
    
    def get_direction_mode(self):
        """Return direction mode: 'positive', 'negative', or 'both'"""
        if self.radio_positive.isChecked():
            return 'positive'
        elif self.radio_negative.isChecked():
            return 'negative'
        else:
            return 'both'
    
    def check_selection(self):
        """Check if valid object is selected"""
        selection = rt.selection
        
        if len(selection) == 0:
            QtWidgets.QMessageBox.warning(self, "No Selection", "Please select an object first.")
            return None
        
        obj = selection[0]
        
        # Check if object is editable mesh/poly
        if not rt.classOf(obj) == rt.Editable_Poly and not rt.classOf(obj) == rt.Editable_mesh:
            # Try to convert to editable poly
            try:
                rt.convertTo(obj, rt.Editable_Poly)
            except:
                QtWidgets.QMessageBox.warning(self, "Invalid Object", 
                    "Please select an Editable Poly or Editable Mesh object.")
                return None
        
        return obj
    
    def get_faces_to_delete(self, obj):
        """Get list of face indices that match the criteria"""
        axes = self.get_selected_axes()
        
        if not axes:
            QtWidgets.QMessageBox.warning(self, "No Axis Selected", 
                "Please select at least one axis (X, Y, or Z).")
            return []
        
        tolerance = self.tolerance_spinbox.value()
        direction_mode = self.get_direction_mode()
        
        # Convert tolerance to radians for dot product comparison
        import math
        tolerance_rad = math.radians(tolerance)
        min_dot = math.cos(tolerance_rad)
        
        # Use a list to collect face indices, then convert to BitArray
        faces_list = []
        num_faces = rt.polyOp.getNumFaces(obj)
        
        for face_idx in range(1, num_faces + 1):
            # Get face normal
            face_normal = rt.polyOp.getFaceNormal(obj, face_idx)
            
            # Normalize the normal vector
            normal_length = rt.length(face_normal)
            if normal_length > 0:
                face_normal = face_normal / normal_length
            else:
                continue
            
            # Check against each selected axis
            for axis in axes:
                should_delete = False
                
                if axis == 'x':
                    dot_product = abs(face_normal.x)
                    if dot_product >= min_dot:
                        if direction_mode == 'both':
                            should_delete = True
                        elif direction_mode == 'positive' and face_normal.x > 0:
                            should_delete = True
                        elif direction_mode == 'negative' and face_normal.x < 0:
                            should_delete = True
                
                elif axis == 'y':
                    dot_product = abs(face_normal.y)
                    if dot_product >= min_dot:
                        if direction_mode == 'both':
                            should_delete = True
                        elif direction_mode == 'positive' and face_normal.y > 0:
                            should_delete = True
                        elif direction_mode == 'negative' and face_normal.y < 0:
                            should_delete = True
                
                elif axis == 'z':
                    dot_product = abs(face_normal.z)
                    if dot_product >= min_dot:
                        if direction_mode == 'both':
                            should_delete = True
                        elif direction_mode == 'positive' and face_normal.z > 0:
                            should_delete = True
                        elif direction_mode == 'negative' and face_normal.z < 0:
                            should_delete = True
                
                if should_delete:
                    faces_list.append(face_idx)
                    break  # No need to check other axes for this face
        
        return faces_list
    
    def preview_faces(self):
        """Preview which faces will be deleted by selecting them"""
        obj = self.check_selection()
        if not obj:
            return
        
        faces_to_delete = self.get_faces_to_delete(obj)
        
        if not faces_to_delete:
            self.info_label.setText("No faces found matching the criteria.")
            QtWidgets.QMessageBox.information(self, "Preview", "No faces match the selected criteria.")
            return
        
        # Set face selection
        rt.polyOp.setFaceSelection(obj, faces_to_delete)
        
        # Switch to face sub-object mode
        rt.subObjectLevel = 4  # Face level
        
        num_selected = len(faces_to_delete)
        self.info_label.setText(f"Preview: {num_selected} face(s) selected and will be deleted.")
        
        QtWidgets.QMessageBox.information(self, "Preview", 
            f"{num_selected} face(s) have been selected.\nThese faces will be deleted when you click 'Delete Faces'.")
    
    def delete_faces(self):
        """Delete faces based on selected criteria"""
        obj = self.check_selection()
        if not obj:
            return
        
        faces_to_delete = self.get_faces_to_delete(obj)
        
        if not faces_to_delete:
            self.info_label.setText("No faces found matching the criteria.")
            QtWidgets.QMessageBox.information(self, "Delete Faces", "No faces match the selected criteria.")
            return
        
        num_faces = len(faces_to_delete)
        
        # Confirm deletion
        reply = QtWidgets.QMessageBox.question(self, "Confirm Deletion",
            f"Are you sure you want to delete {num_faces} face(s)?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No)
        
        if reply == QtWidgets.QMessageBox.Yes:
            # Delete the faces
            rt.polyOp.deleteFaces(obj, faces_to_delete)
            
            self.info_label.setText(f"Success! Deleted {num_faces} face(s).")
            
            QtWidgets.QMessageBox.information(self, "Success", 
                f"Successfully deleted {num_faces} face(s).")
            
            # Exit sub-object mode
            rt.subObjectLevel = 0

def show_ui():
    """Show the UI"""
    global delete_face_ui
    
    try:
        delete_face_ui.close()
        delete_face_ui.deleteLater()
    except:
        pass
    
    delete_face_ui = DeleteFaceByNormalUI()
    delete_face_ui.show()

# Run the script
if __name__ == "__main__":
    show_ui()
