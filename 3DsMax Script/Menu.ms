-- Define MacroScripts that will be executed when clicking menu items
macroScript Run_3DMax24_Final_BenHayDung
category:"BENCGNDEMO"
buttonText:"3DMax24_Final_BenHayDung"
tooltip:"Run 3DMax24_Final_BenHayDung.ms"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\Max BenRemake\P_Scripts\None\3DMax24_Final_BenHayDung.ms" ) catch( messageBox (getCurrentException()) title:"3DMax24_Final_BenHayDung" )
    )
)

macroScript Run_CheckSameColorMtl
category:"BENCGNDEMO"
buttonText:"Check Same Color Material"
tooltip:"Run checksameColormtl.py"
(
    on execute do
    (
        try( python.ExecuteFile @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\checksameColormtl.py" ) catch()
    )
)

macroScript Run_IDMaterial
category:"BENCGNDEMO"
buttonText:"ID Material Editor"
tooltip:"Run IDmaterial.py"
(
    on execute do
    (
        try( python.ExecuteFile @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\IDmaterial.py" ) catch()
    )
)

macroScript Run_DeleteFace
category:"BENCGNDEMO"
buttonText:"Delete Face"
tooltip:"Run deleteface.py"
(
    on execute do
    (
        try( python.ExecuteFile @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\deleteface.py" ) catch()
    )
)

macroScript Run_CheckMaterial
category:"BENCGNDEMO"
buttonText:"Check Material"
tooltip:"Run checkmaterial.py"
(
    on execute do
    (
        try( python.ExecuteFile @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\checkmaterial.py" ) catch()
    )
)

macroScript Run_InstanceReplace
category:"BENCGNDEMO"
buttonText:"Instance Replace"
tooltip:"Run instance replace.ms"
(
    on execute do
    (
        try( fileIn @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\instance replace.ms" ) catch()
    )
)

macroScript Run_LinkBack
category:"BENCGNDEMO"
buttonText:"LinkBack"
tooltip:"Run linkback.py"
(
    on execute do
    (
        try( python.ExecuteFile @"d:\3dmax_bencgn\3dmax_bencgn\3DsMax Script\linkback.py" ) catch()
    )
)

macroScript Run_StraightenTool
category:"BENCGNDEMO"
buttonText:"StraightenTool"
tooltip:"Run StraightenTool.ms"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\StraightenTool.ms" ) catch( messageBox (getCurrentException()) title:"StraightenTool" )
    )
)

macroScript Run_BenCGN_Codex_Bridge
category:"BENCGNDEMO"
buttonText:"BenCGN_Codex_Bridge"
tooltip:"Run BenCGN_Codex_Bridge.ms"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\forBrige3DsMax\BenCGN_Codex_Bridge.ms" ) catch( messageBox (getCurrentException()) title:"BenCGN_Codex_Bridge" )
    )
)

macroScript Run_RenamePro
category:"BENCGNDEMO"
buttonText:"RenamePro"
tooltip:"Run RenamePro.ms"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\3dsmaxRenamepro\RenamePro.ms" ) catch( messageBox (getCurrentException()) title:"RenamePro" )
    )
)

macroScript Run_TreeLayoutTool
category:"BENCGNDEMO"
buttonText:"TreeLayoutTool"
tooltip:"Run TreeLayoutTool.py"
(
    on execute do
    (
        try( python.ExecuteFile @"D:\3dmax_bencgn\3dmax_bencgn\bencgn\3DsMax\TreeLayoutTool.py" ) catch( messageBox (getCurrentException()) title:"TreeLayoutTool" )
    )
)

macroScript Run_BenCGN_Arnold_AO_Max
category:"BENCGNDEMO"
buttonText:"Arnold AO Baker"
tooltip:"Run BenCGN_Arnold_AO_Max_v1.0.5.mzp"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\ArchTool\BenCGN_Arnold_AO_Max_v1.0.5.mzp" ) catch( messageBox (getCurrentException()) title:"BenCGN Arnold AO" )
    )
)

macroScript Run_BenCGN_Map_Baker
category:"BENCGNDEMO"
buttonText:"Map Baker"
tooltip:"Run BenCGN_Map_Baker_v1.0.1.mzp"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\ArchTool\BenCGN_Map_Baker_v1.0.1.mzp" ) catch( messageBox (getCurrentException()) title:"BenCGN Map Baker" )
    )
)

macroScript Run_ZSnap
category:"BENCGNDEMO"
buttonText:"ZSnap"
tooltip:"Run ZSnap.ms"
(
    on execute do
    (
        try( fileIn @"D:\3dmax_bencgn\3dmax_bencgn\bencgn\3DsMax\ZSnap.ms" ) catch( messageBox (getCurrentException()) title:"ZSnap" )
    )
)

-- Execute in a block to avoid top-level local declaration errors
(
    -- Check 3ds Max version to use the correct Menu API
    local maxVer = (maxVersion())[1]

    if maxVer >= 27000 then
    (
        -- ============== 3ds Max 2025+ Hybrid Python Qt Injection ==============
        global pyMenuScript2025 = "
import qtmax
from PySide6 import QtWidgets, QtCore
import pymxs

def inject_cui_menu():
    try:
        main_window = qtmax.GetQMaxMainWindow()
        menu_bar = main_window.menuBar()
        
        # Remove old if exists
        for action in menu_bar.actions():
            if action.text() == 'BENCGNDEMO':
                menu_bar.removeAction(action)
                
        bencgn_menu = QtWidgets.QMenu('BENCGNDEMO', main_window)
        actBenHayDung = bencgn_menu.addAction('3DMax24_Final_BenHayDung')
        actBenHayDung.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_3DMax24_Final_BenHayDung'))
        
        act1 = bencgn_menu.addAction('Check Same Color Mtl')
        act1.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_CheckSameColorMtl'))
        
        act2 = bencgn_menu.addAction('ID Material Editor')
        act2.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_IDMaterial'))
        
        bencgn_menu.addSeparator()
        
        act3 = bencgn_menu.addAction('Delete Face')
        act3.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_DeleteFace'))
        
        act4 = bencgn_menu.addAction('Check Material')
        act4.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_CheckMaterial'))
        
        act5 = bencgn_menu.addAction('Instance Replace')
        act5.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_InstanceReplace'))
        
        act6 = bencgn_menu.addAction('LinkBack')
        act6.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_LinkBack'))
        
        act7 = bencgn_menu.addAction('StraightenTool')
        act7.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_StraightenTool'))

        act8 = bencgn_menu.addAction('BenCGN_Codex_Bridge')
        act8.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_BenCGN_Codex_Bridge'))

        act9 = bencgn_menu.addAction('RenamePro')
        act9.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_RenamePro'))

        act10 = bencgn_menu.addAction('TreeLayoutTool')
        act10.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_TreeLayoutTool'))

        act11 = bencgn_menu.addAction('Arnold AO Baker')
        act11.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_BenCGN_Arnold_AO_Max'))

        act12 = bencgn_menu.addAction('Map Baker')
        act12.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_BenCGN_Map_Baker'))

        act13 = bencgn_menu.addAction('ZSnap')
        act13.triggered.connect(lambda: pymxs.runtime.macros.run('BENCGNDEMO', 'Run_ZSnap'))

        menu_bar.addMenu(bencgn_menu)
        print('Menu BENCGNDEMO mapped via PySide6 to Max 2025 QMenuBar.')
    except Exception as e:
        print('Error injecting menu:', e)

# Trigger 2.5 seconds after the CUI callback fires, to ensure Workspaces have finished loading UI!
QtCore.QTimer.singleShot(2500, inject_cui_menu)
"
        global ExecutePyMenu2025
        fn ExecutePyMenu2025 = (
            try ( python.Execute pyMenuScript2025 ) catch()
        )
        
        -- Móc trực tiếp vào sự kiện 'cuiRegisterMenus' - Đây là lúc Max 2025 đập đi xây lại giao diện!
        callbacks.removeScripts id:#BencgnCuiMenu
        callbacks.addScript #cuiRegisterMenus "ExecutePyMenu2025()" id:#BencgnCuiMenu
        
        -- Kích hoạt ngay lập tức nếu bạn load code này bằng tay lần đầu
        ExecutePyMenu2025()
        print "BENCGNDEMO queued for PySide6 Injection (Max 2025 Hybrid)..."
    )
    else
    (
        -- ============== 3ds Max Pre-2025 Legacy menuMan System ==============
        fn createBencgnLegacyMenu =
        (
            local mainMenu = menuMan.getMainMenuBar()
            local menuName = "BENCGNDEMO"
            
            -- Create new SubMenu
            local newMenu = menuMan.createMenu menuName
            local itemBenHayDung = menuMan.createActionItem "Run_3DMax24_Final_BenHayDung" "BENCGNDEMO"
            local item1 = menuMan.createActionItem "Run_CheckSameColorMtl" "BENCGNDEMO"
            local item2 = menuMan.createActionItem "Run_IDMaterial" "BENCGNDEMO"
            local sep1 = menuMan.createSeparatorItem()
            local item3 = menuMan.createActionItem "Run_DeleteFace" "BENCGNDEMO"
            local item4 = menuMan.createActionItem "Run_CheckMaterial" "BENCGNDEMO"
            local item5 = menuMan.createActionItem "Run_InstanceReplace" "BENCGNDEMO"
            local item6 = menuMan.createActionItem "Run_LinkBack" "BENCGNDEMO"
            local item7 = menuMan.createActionItem "Run_StraightenTool" "BENCGNDEMO"
            local item8 = menuMan.createActionItem "Run_BenCGN_Codex_Bridge" "BENCGNDEMO"
            local item9 = menuMan.createActionItem "Run_RenamePro" "BENCGNDEMO"
            local item10 = menuMan.createActionItem "Run_TreeLayoutTool" "BENCGNDEMO"
            local item11 = menuMan.createActionItem "Run_BenCGN_Arnold_AO_Max" "BENCGNDEMO"
            local item12 = menuMan.createActionItem "Run_BenCGN_Map_Baker" "BENCGNDEMO"
            local item13 = menuMan.createActionItem "Run_ZSnap" "BENCGNDEMO"
            
            newMenu.addItem itemBenHayDung -1
            newMenu.addItem item1 -1
            newMenu.addItem item2 -1
            newMenu.addItem sep1 -1
            newMenu.addItem item3 -1
            newMenu.addItem item4 -1
            newMenu.addItem item5 -1
            newMenu.addItem item6 -1
            newMenu.addItem item7 -1
            newMenu.addItem item8 -1
            newMenu.addItem item9 -1
            newMenu.addItem item10 -1
            newMenu.addItem item11 -1
            newMenu.addItem item12 -1
            newMenu.addItem item13 -1

            local subMenuItem = menuMan.createSubMenuItem menuName newMenu
            mainMenu.addItem subMenuItem -1
            menuMan.updateMenuBar()
            print "Menu 'BENCGNDEMO' created successfully (Legacy system)."
        )

        createBencgnLegacyMenu()
    )
)
