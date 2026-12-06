
try:
    from skillbridge import Workspace
except ImportError:
    pass

try: 
    import pyAether as ae
except ImportError:
    pass

class JwPySkillApi:
    def __init__(self, ws=None):
        self.ws = ws

    # 属性名映射表: pyAether -> skill
    _sg_mapping = {"bbox": "bBox"}

    def getSGq(self, obj, prop: str):
        # query obj property,return value
        # 输入 prop 可以是映射表任意一端的名字,自动解析到当前后端
        if self.ws is None:
            rev = {v: k for k, v in self._sg_mapping.items()}
            return getattr(obj, rev.get(prop, prop))
        return self.ws["getSG"](obj, self._sg_mapping.get(prop, prop))

    def geGetSelSet(self):
        # 获取选中的元素,return list
        if self.ws is None:
            return ae.aeGetSelSet()
        return self.ws["geGetSelSet"]()

    def geGetEditCellView(self):
        # 获取当前open cellview,return cellview object
        if self.ws is None:
            da = ae.aeGetActiveDa() 
            return ae.aeGetCellView(da)
        return self.ws["geGetEditCellView"]()

    def dbOpenCellViewByType(self, lib, cell, view, viewType, mode='r', contextCv=None):
        # 打开指定类型的cellview, return cv object
        # mode can be 'r', 'w', 'a'

        if self.ws is None:
            return ae.dbOpenCVByType(lib, cell, view, viewType, contextCv)
        return self.ws["dbOpenCellViewByType"](lib, cell, view, viewType, mode, contextCv)

    def dbClose(self, cv):
        # 关闭cellview
        if self.ws is None:
            return ae.dbCloseCV(cv)
        return self.ws["dbClose"](cv)

    def dbSave(self, cv):
        # 保存cellview
        if self.ws is None:
            return ae.dbSaveCV(cv)
        return self.ws["dbSave"](cv)

    def dbpurge(self, cv):
        # force close cellview if dbclose is not close cellview use this method
        if self.ws is None:
            return ae.dbPurgeCV(cv)
        return self.ws["dbPurge"](cv)

    def dbTransformBBox(self, bbox, transform):
        # transform pcell or inst bbox to current cellview real bbox
        if self.ws is None:
            bbox = ae.emyBoxF(bbox[0], bbox[1])
            offsetPoint = ae.emyPointF(transform[0])
            orient = ae.emyString(transform[1])
            return ae.dbTransformBBox(bbox=bbox,offsetPoint=offsetPoint,orient=orient)
        return self.ws["dbTransformBBox"](bbox, transform)

    def dbGetObj(self, lib, cellname=None, viewname=None):
        # get object by lib, cellname, viewname
        # 参数校验：选 view 必须填 cell
        if viewname is not None and cellname is None:
            raise ValueError("cellname is required when viewname is provided")

        if self.ws is None:
            if cellname is None:
                return ae.dbGetObj(lib)
            elif viewname is None:
                return ae.dbGetObj(lib, cellname)
            else:
                return ae.dbGetObj(lib, cellname, viewname)
        else:
            if cellname is None:
                return self.ws["dbGetObj"](lib)
            elif viewname is None:
                return self.ws["dbGetObj"](lib, cellname)
            else:
                return self.ws["dbGetObj"](lib, cellname, viewname)

    def dbGetAnyInstSwitchMaster(self, inst, viewname):
        # Switches into a different view of a master cell and opens the corresponding cellview.
        if self.ws is None:
            return ae.dbGetAnyInstSwitchMaster(inst, viewname)
        return self.ws["dbGetAnyInstSwitchMaster"](inst, viewname)

    def dbCreateLib(self, libName, libPath="", attachLib=""):
        # 创建库, return lib object
        if self.ws is None:
            ae.dbCreateLib(libName, libPath, attachLib)
            return dmGetObj(libName)
        if libPath == "":
            libid = self.ws["dbCreateLib"](libName)
            if attachLib != "":
                self.techBindTechFile(libid, attachLib)
        else:
            libid = self.ws["dbCreateLib"](libName, libPath)
            if attachLib != "":
                self.techBindTechFile(libid, attachLib)
        return libid

    def dbCreateInst(self, cellView, master, name, point, orient, stopIndex=None):
        # 创建instance, return inst object
        if self.ws is None:
            return ae.dbCreateInst(cellView, master, name, point, orient, stopIndex)
        if stopIndex is None:
            return self.ws["dbCreateInst"](cellView, master, name, point, orient)
        return self.ws["dbCreateInst"](cellView, master, name, point, orient, stopIndex)

    def dbCreateDot(self, cellView, layername, point, purpose="drawing"):
        # 创建点, return dot object
        if self.ws is None:
            return ae.dbCreateDot(cellView, [layername, purpose], point)
        return self.ws["dbCreateDot"](cellView, [layername, purpose], point)

    def dbCreateLine(self, cellView, layername, point1, point2, purpose="drawing"):
        # 创建线, return line object
        if self.ws is None:
            points = ae.vector1D_emyPointF()
            points.append(ae.emyPointF(point1))
            points.append(ae.emyPointF(point2))
            return ae.dbCreateLine(cellView, [layername, purpose], points)
        points = [point1, point2]
        return self.ws["dbCreateLine"](cellView, [layername, purpose], points)  

    def dbCreateRect(self, cellView, layername, point1, point2, purpose="drawing"):
        # 创建矩形, return rect object
        if self.ws is None:
            points = ae.emyBoxF(point1, point2)
            return ae.dbCreateRect(cellView, [layername, purpose], points)
        points = [point1, point2]
        return self.ws["dbCreateRect"](cellView, [layername, purpose], points)  

    def dbDeleteObject(self, obj):
        # Deletes one of the following objects: shapes, nets, terminals, instance terminals, pins, instance pins, mosaics, instances, mosaic instances, properties, groups, and group members. Any other object type produces an error.
        if self.ws is None:
            return ae.dbDeletel(obj)
        return self.ws["dbDeleteObject"](obj)

    def dbShapeQuery(self, cellView, layer, point, purpose="drawing", start=0, stop=32):
        # 查询cellview中点point所属的shape, return shape object list and real bbox list
        queryShapeList = []
        if self.ws is None:
            queryInfo = ae.dbShapeQueryEx(cellView, point, layer, purpose, start, stop)
            for shapeInfo in queryInfo:
                queryShapeList.append([shapeInfo, shapeInfo.bbox])
        else:
            queryInfo = self.ws["dbShapeQuery"](cellView, [layer, purpose], point, start, stop)
            for shapeInfo in queryInfo:
                if not isinstance(shapeInfo, list):
                    queryShapeList.append([shapeInfo, self.getSGq(shapeInfo, "bBox")])
                else:
                    shape = shapeInfo[-1]
                    bbox = self.ws["dbGetHierPathTransform"](shapeInfo)
                    queryShapeList.append([shape, bbox])
        return queryShapeList   

    def schCreateWire(self, cellView, points, entryMethod="draw", routeMethod="full", x_snap=0.0625, y_snap=0.0625, width=None):
        # 在schematic中画线, points为坐标列表 [[x1,y1],[x2,y2],...], return tuple wire object
        if self.ws is None:
            if not width:
                width = 0.0625
            return ae.dbCrtSchWire(cellView, points, width=width)
        if not width:
            width = 0
        return self.ws["schCreateWire"](cellView, entryMethod, routeMethod, points, x_snap, y_snap, width)

    def schCreateWireLabel(self, cellView,wire, points, text, justufy="lowerCenter", orient="R0", fontStyle="stick",fontHeight=0.0625):
        # 在schematic中画线, points为坐标列表 [[x1,y1],[x2,y2],...], return wire label object
        if self.ws is None:
            return ae.dbCrtSchWireLabel(cellView, wire, point=points, name=text, justify=justufy, orient=orient, font=fontStyle, height=fontHeight)
        return self.ws["schCreateWireLabel"](cellView, wire, points, text, justufy, orient, fontStyle, fontHeight, None)

    def schCreatePin(self, cellView, master, termName, direction, origin, orientation="R0", offSheetP=None):
        # 在schematic中创建pin实例, return pin对象
        if self.ws is None:
            return ae.schCreatePin(cellView, master, termName, direction, offSheetP, origin, orientation)
        return self.ws["schCreatePin"](cellView, master, termName, direction, offSheetP, origin, orientation)

    def techBindTechFile(self, lib, techLibName):
        # 绑定技术库
        if self.ws is None:
            return ae.techBindTechFile(lib, techLibName)
        else:
            return self.ws["techBindTechFile"](lib, techLibName)

    def leReplaceAnyInstMaster(self, inst, lib=None, cell=None, view=None):
        # 替换实例的master
        if self.ws is None:
            return ae.aeReplaceInstMaster([inst], lib, cell, view)
        return self.ws["leReplaceAnyInstMaster"](inst, lib, cell, view)
    








def JwRun():
    port = "jianwen_liao"
    ws = Workspace.open(port)
    api = JwPySkillApi()
    cv = api.geGetEditCellView()
    wire = api.schCreateWire(cv, [[0, 0], [0, 1]])
    print(wire)
    label = api.schCreateWireLabel(cv, wire[0], [0,0.5], "test")
