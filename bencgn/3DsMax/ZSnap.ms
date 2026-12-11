-- ZSnap.ms  -  snap vertices of an Editable Poly along Z onto the faces of other objects.
-- Run: drag into viewport / Scripting > Run Script. A "Z Snap" dialog opens.
-- Also registers a macroScript (Customize > category "VersoPlace") so you can put it on a toolbar/quad.
--
-- Usage: select an Editable Poly, go to Vertex (or Edge/Face) sub-object level, select the verts,
-- press [Z Snap]. Verts stacked at the same XY (top/bottom of a thick strip) are grouped: the LOWEST one
-- is raycast straight down (-Z) onto the first face of any OTHER visible geometry and the whole stack
-- moves by that delta (thickness kept). Untick 'Keep thickness' to snap every vert individually. At object level (no sub-object) ALL vertices are snapped.
-- 'Object snap': moves whole selected objects (trees, props) down so their lowest vertex touches the ground;
--     'Align to slope' also rotates them (cars) to follow the ground plane under their bottom verts.
-- 'Keep top flat': on sloped ground the bottoms follow the slope but the top of each building stays level.

global rolZSnap
try (destroyDialog rolZSnap) catch ()

-- Collect world-space bbox + node of every visible geometry not in `exclude`.
fn zsnapCandidates exclude =
(
	local list = #()
	for o in geometry where (not o.isHidden) and (findItem exclude o == 0) do
		append list #(o, o.min, o.max)
	list
)

-- Z of the nearest face under point p; with both:true also faces slightly ABOVE it (searched up to maxDist, or 1 unit
-- if maxDist is 0). undefined if none.
fn zsnapFindZ cands p both:false maxDist:0.0 =
(
	local eps = 0.001
	local bestZ = undefined
	local bestD = 1e30
	for c in cands do
	(
		local mn = c[2]
		local mx = c[3]
		if p.x < mn.x or p.x > mx.x or p.y < mn.y or p.y > mx.y do continue

		if mn.z <= p.z + eps do -- something may be below
		(
			local h = try (intersectRay c[1] (ray [p.x, p.y, p.z + eps] [0, 0, -1])) catch (undefined)
			if h != undefined do
			(
				local d = abs (h.pos.z - p.z)
				if d < bestD and (maxDist <= 0.0 or d <= maxDist) do (bestD = d; bestZ = h.pos.z)
			)
		)
		if both and mx.z >= p.z - eps do -- vert may sit BELOW a face: cast down from above, keep faces above p
		(
			-- (faces are single-sided, so casting upward from below would miss them)
			local z0 = p.z + (if maxDist > 0.0 then maxDist else 1.0)
			for k = 1 to 6 do
			(
				local h = try (intersectRay c[1] (ray [p.x, p.y, z0] [0, 0, -1])) catch (undefined)
				if h == undefined or h.pos.z < p.z - eps do exit
				local d = abs (h.pos.z - p.z)
				if d < bestD and (maxDist <= 0.0 or d <= maxDist) do (bestD = d; bestZ = h.pos.z)
				z0 = h.pos.z - 0.001
			)
		)
	)
	bestZ
)

-- Vertex indices to process for this Editable Poly, based on the current sub-object level.
fn zsnapTargetVerts obj =
(
	case subObjectLevel of
	(
		1: (polyop.getVertSelection obj)
		2: (polyop.getVertsUsingEdge obj (polyop.getEdgeSelection obj))
		3: (polyop.getVertsUsingEdge obj (polyop.getEdgeSelection obj))
		4: (polyop.getVertsUsingFace obj (polyop.getFaceSelection obj))
		5: (polyop.getVertsUsingFace obj (polyop.getFaceSelection obj))
		default: (#{1..(polyop.getNumVerts obj)})
	)
)

-- element id (a face index of the connected element) for every vertex, so each building is handled alone
fn zsnapElementMap obj =
(
	local map = #()
	map[polyop.getNumVerts obj] = 0
	local done = #{}
	for f = 1 to (polyop.getNumFaces obj) where not done[f] do
	(
		local el = try (polyop.getElementsUsingFace obj #{f}) catch (#{f})
		done = done + el
		for v in (polyop.getVertsUsingFace obj el) do map[v] = f
	)
	map
)

-- FLAT TOP mode. Per element (building): its lowest verts (the "bottoms") are snapped one by one onto the
-- ground, so they follow the slope. EVERY other vert (walls, roof, ridges) moves rigidly by ONE common dz,
-- so the roof keeps its exact shape and its eave line stays level.
--   flatMode 1: dz = largest rise among the bottoms  -> roof = highest ground + original height
--   flatMode 2: dz = 0                               -> roof keeps its original Z
fn zsnapFlat obj cands offset:0.0 both:false maxDist:0.0 flatMode:1 =
(
	local snapped = 0
	local missed = 0
	local elemOf = zsnapElementMap obj
	local groups = Dictionary #string
	for v in (zsnapTargetVerts obj) do
	(
		local k = elemOf[v] as string
		local e = #(v, polyop.getVert obj v)
		if groups[k] == undefined then groups[k] = #(e) else append groups[k] e
	)
	for k in groups.keys do
	(
		local verts = groups[k]
		local zmin = 1e30
		local zmax = -1e30
		for e in verts do (zmin = amin zmin e[2].z; zmax = amax zmax e[2].z)
		local tolB = amax 0.01 (0.02 * (zmax - zmin)) -- "bottom" = within 2% of the element height of its lowest vert
		local bottoms = #()
		local others = #()
		for e in verts do (if e[2].z <= zmin + tolB then append bottoms e else append others e)

		local hits = #()
		local rise = undefined
		for e in bottoms do
		(
			local z = zsnapFindZ cands e[2] both:both maxDist:maxDist
			append hits #(e, z)
			if z != undefined do
			(
				local r = z + offset - e[2].z
				if rise == undefined or r > rise do rise = r
			)
		)
		local dzTop = if flatMode == 2 or rise == undefined then 0.0 else rise

		for h in hits do
		(
			if h[2] == undefined then missed += 1
			else (polyop.setVert obj h[1][1] [h[1][2].x, h[1][2].y, h[2] + offset]; snapped += 1)
		)
		for e in others do
		(
			polyop.setVert obj e[1] [e[2].x, e[2].y, e[2].z + dzTop]
			snapped += 1
		)
	)
	#(snapped, missed)
)

-- Returns #(snapped, missed). Must be called inside `undo`.
-- flatTop:true     -> see zsnapFlat (bottoms follow the slope, the rest of the building moves rigidly).
-- keepStack:true   -> verts sharing the same XY (top/bottom of a thick strip) form a "stack": only the
--                     LOWEST vert is raycast, the whole stack moves by that delta (thickness kept).
--                     false -> every vert snaps on its own (flattens).
-- followLoose:true -> a vert that is alone at its XY (e.g. the inner top edge of a strip) does NOT snap to
--                     the ground by itself; it takes the delta of the nearest stack (within followDist),
--                     so the top surface stays level with the stack it belongs to.
fn zsnapObject obj cands offset:0.0 both:false maxDist:0.0 keepStack:true followLoose:true followDist:2.0 flatTop:false flatMode:1 =
(
	if flatTop do return (zsnapFlat obj cands offset:offset both:both maxDist:maxDist flatMode:flatMode)

	local snapped = 0
	local missed = 0
	local tol = 0.002 -- XY tolerance (system units) for "same position"
	local stacks = Dictionary #string
	for v in (zsnapTargetVerts obj) do
	(
		local p = polyop.getVert obj v -- world space
		local key = if keepStack then ((floor (p.x / tol + 0.5)) as integer) as string + "_" + ((floor (p.y / tol + 0.5)) as integer) as string else v as string
		if stacks[key] == undefined then stacks[key] = #(#(v, p)) else append stacks[key] #(v, p)
	)

	local anchorPos = #() -- XY of lowest vert of every snapped multi-vert stack
	local anchorDz = #()
	local loose = #()
	for key in stacks.keys do
	(
		local stack = stacks[key]
		if stack.count == 1 then (append loose stack[1]; continue)
		local low = stack[1]
		for e in stack where e[2].z < low[2].z do low = e
		local z = zsnapFindZ cands low[2] both:both maxDist:maxDist
		if z == undefined then missed += stack.count
		else
		(
			local dz = z + offset - low[2].z
			for e in stack do polyop.setVert obj e[1] (e[2] + [0, 0, dz])
			snapped += stack.count
			append anchorPos low[2]
			append anchorDz dz
		)
	)

	local fd2 = followDist * followDist
	for e in loose do
	(
		local p = e[2]
		local dz = undefined
		if followLoose and anchorPos.count > 0 do
		(
			local best = fd2
			for i = 1 to anchorPos.count do
			(
				local dx = anchorPos[i].x - p.x
				local dy = anchorPos[i].y - p.y
				local d2 = dx * dx + dy * dy
				if d2 <= best do (best = d2; dz = anchorDz[i])
			)
		)
		if dz == undefined do
		(
			local z = zsnapFindZ cands p both:both maxDist:maxDist
			if z != undefined do dz = z + offset - p.z
		)
		if dz == undefined then missed += 1
		else (polyop.setVert obj e[1] (p + [0, 0, dz]); snapped += 1)
	)
	#(snapped, missed)
)

-- OBJECT SNAP helpers ------------------------------------------------------------------------------
-- Lowest point(s) of a node measured along `up` (default world Z), in WORLD space:
-- #(minHeight, #(bottom vert positions)) or undefined. Works for any geometry (poly, mesh, modified,
-- instanced) through snapshotAsMesh.
fn zsnapLowest node up:[0,0,1] =
(
	local m = try (snapshotAsMesh node) catch (undefined)
	if m == undefined do return undefined
	local res = undefined
	local n = m.numverts
	if n > 0 do
	(
		local tm = node.objectTransform
		-- snapshotAsMesh is normally already in WORLD space. Safety net: if the mesh bbox is not inside the node's
		-- world bbox (which is the bbox of the rotated box, so it is only ever >= the mesh), treat it as local.
		local mn = [1e30, 1e30, 1e30]
		local mx = [-1e30, -1e30, -1e30]
		for i = 1 to n do
		(
			local p = getVert m i
			if p.x < mn.x do mn.x = p.x
			if p.y < mn.y do mn.y = p.y
			if p.z < mn.z do mn.z = p.z
			if p.x > mx.x do mx.x = p.x
			if p.y > mx.y do mx.y = p.y
			if p.z > mx.z do mx.z = p.z
		)
		local rmin = mn.z
		local rmax = mx.z
		local pad = (node.max - node.min) * 0.1 + [0.01, 0.01, 0.01]
		local isWorld = (mn.x >= node.min.x - pad.x) and (mn.y >= node.min.y - pad.y) and (mn.z >= node.min.z - pad.z) and (mx.x <= node.max.x + pad.x) and (mx.y <= node.max.y + pad.y) and (mx.z <= node.max.z + pad.z)
		local hmin = rmin
		local hmax = rmax
		if not (isWorld and up == [0,0,1]) do
		(
			hmin = 1e30
			hmax = -1e30
			for i = 1 to n do
			(
				local p = if isWorld then (getVert m i) else ((getVert m i) * tm)
				local h = dot p up
				if h < hmin do hmin = h
				if h > hmax do hmax = h
			)
		)
		local tolB = amax 0.005 (0.01 * (hmax - hmin)) -- "bottom" = lowest 1% of the object's height
		local pts = #()
		for i = 1 to n do
		(
			local p = if isWorld then (getVert m i) else ((getVert m i) * tm)
			if (dot p up) <= hmin + tolB do append pts p
		)
		if pts.count > 60 do -- a flat base can have thousands of verts: sample evenly
		(
			local step = pts.count / 60.0
			pts = for k = 0 to 59 collect pts[(k * step) as integer + 1]
		)
		res = #(hmin, pts)
	)
	delete m
	res
)

-- Least-squares plane z = a*x + b*y + c through points; returns #(a, b) or undefined if (nearly) collinear.
fn zsnapFitPlane pts =
(
	local n = pts.count
	if n < 3 do return undefined
	local mx = 0.0
	local my = 0.0
	local mz = 0.0
	for p in pts do (mx += p.x; my += p.y; mz += p.z)
	mx /= n; my /= n; mz /= n
	local sxx = 0.0
	local sxy = 0.0
	local syy = 0.0
	local sxz = 0.0
	local syz = 0.0
	for p in pts do
	(
		local dx = p.x - mx
		local dy = p.y - my
		local dz = p.z - mz
		sxx += dx * dx; sxy += dx * dy; syy += dy * dy; sxz += dx * dz; syz += dy * dz
	)
	local det = sxx * syy - sxy * sxy
	local tr = sxx + syy
	if tr < 1e-8 or det < 1e-4 * tr * tr do return undefined
	#((sxz * syy - syz * sxy) / det, (syz * sxx - sxz * sxy) / det)
)

-- Rodrigues rotation of vector v by `ang` degrees about unit axis k
fn zsnapRotVec v k ang =
(
	local ct = cos ang
	local st = sin ang
	v * ct + (cross k v) * st + k * ((dot k v) * (1.0 - ct))
)

-- Moves every selected object straight along Z so its lowest vertex(es) rest on the face below.
-- If several bottom verts hit different heights (flat base on a slope) the object rests on the HIGHEST one,
-- so it never sinks into the ground.
-- tilt:true -> first the object is ROTATED so its up axis follows the ground plane fitted through the ground
--              heights under its bottom verts (e.g. the 4 tyres of a car). Yaw is kept (minimal rotation about
--              the contact centroid); the angle is limited to maxTilt degrees.
-- Returns #(moved, missed, tilted).
fn zsnapObjects offset:0.0 both:false maxDist:0.0 tilt:false maxTilt:30.0 =
(
	local objs = for o in selection where (superClassOf o == GeometryClass) and (not o.isFrozen) collect o
	if objs.count == 0 do return undefined
	local cands = zsnapCandidates objs
	local moved = 0
	local missed = 0
	local tilted = 0
	undo "Z Snap Objects" on
	(
		for o in objs do
		(
			local tm0 = o.transform
			local up = [0, 0, 1]
			if tilt do (local u = normalize o.transform.row3; if u.z > 0.5 do up = u)
			local low = zsnapLowest o up:up
			local pts = if low == undefined then #() else low[2]

			-- 1) tilt to the ground plane
			if tilt and pts.count >= 3 do
			(
				local gp = #()
				for p in pts do
				(
					local g = zsnapFindZ cands p both:both maxDist:maxDist
					if g != undefined do append gp [p.x, p.y, g]
				)
				local fit = zsnapFitPlane gp
				if fit != undefined do
				(
					local nrm = normalize [-fit[1], -fit[2], 1.0]
					local ang = acos (amin 1.0 (amax -1.0 (dot up nrm)))
					local k = cross up nrm
					if ang > 0.01 and (length k) > 1e-9 do
					(
						if ang > maxTilt do ang = maxTilt
						k = normalize k
						local R = matrix3 (zsnapRotVec [1,0,0] k ang) (zsnapRotVec [0,1,0] k ang) (zsnapRotVec [0,0,1] k ang) [0,0,0]
						local c = [0, 0, 0]
						for p in pts do c += p
						c /= pts.count
						local W = (transMatrix -c) * R * (transMatrix c)
						o.transform = o.transform * W
						pts = for p in pts collect (p * W)
						tilted += 1
					)
				)
			)

			-- 2) drop it so the lowest contact rests on the ground
			local rise = undefined
			for p in pts do
			(
				local z = zsnapFindZ cands p both:both maxDist:maxDist
				if z != undefined do
				(
					local r = z + offset - p.z
					if rise == undefined or r > rise do rise = r
				)
			)
			if rise == undefined then
			(
				o.transform = tm0 -- nothing to rest on: leave the object exactly as it was
				missed += 1
			)
			else (in coordsys world move o [0, 0, rise]; moved += 1)
		)
	)
	#(moved, missed, tilted)
)

-- Entry point used by the button. Returns a status string.
fn zsnapRun offset:0.0 both:false maxDist:0.0 keepStack:true followLoose:true flatTop:false flatMode:1 objSnap:false tilt:false maxTilt:30.0 =
(
	if objSnap do
	(
		local r = zsnapObjects offset:offset both:both maxDist:maxDist tilt:tilt maxTilt:maxTilt
		if r == undefined do return "Select the objects (trees, props) first."
		completeRedraw()
		format "[ZSnap] moved % objects (% tilted), % had no face hit
" r[1] r[3] r[2]
		return ((r[1] as string) + " moved" + (if tilt then " (" + (r[3] as string) + " tilted)" else "") + ", " + (r[2] as string) + " no hit" + (if r[2] > 0 and not both then " (try 'Also snap up')" else ""))
	)
	local objs = for o in selection where classof o == Editable_Poly collect o
	if objs.count == 0 do return "Select an Editable Poly first."
	if subObjectLevel > 0 and (zsnapTargetVerts objs[1]).numberSet == 0 do
		return "No vertices selected."

	local cands = zsnapCandidates objs
	if cands.count == 0 do return "No other visible geometry to snap to."

	local snapped = 0
	local missed = 0
	undo "Z Snap" on
	(
		for o in objs do
		(
			local r = zsnapObject o cands offset:offset both:both maxDist:maxDist keepStack:keepStack followLoose:followLoose flatTop:flatTop flatMode:flatMode
			snapped += r[1]
			missed += r[2]
		)
	)
	completeRedraw()
	format "[ZSnap] snapped % verts, % had no face hit\n" snapped missed
	(snapped as string) + " snapped, " + (missed as string) + " no hit"
)

rollout rolZSnap "Z Snap" width:260
(
	button btnSnap "Z Snap" width:170 height:40 toolTip:"Snap selected vertices down (-Z) onto faces of other objects"
	spinner spOffset "Offset:" range:[-1000000, 1000000, 0] type:#worldunits fieldWidth:70 align:#right
	spinner spMax "Max dist:" range:[0, 1000000, 0] type:#worldunits fieldWidth:70 align:#right
	checkbox chkObj "Object snap (trees, props)" checked:false toolTip:"Moves each selected object straight along Z so its lowest vertex rests on the face below (no floating). Ignores the vertex options below."
	checkbox chkTilt "Align to slope (rotate)" checked:false enabled:false toolTip:"Object snap only: rotate the object so it follows the ground plane under its bottom verts (cars: tyres), then rest it on the ground"
	spinner spTilt "Max tilt (deg):" range:[0, 89, 30] type:#float fieldWidth:50 enabled:false align:#right
	checkbox chkStack "Keep thickness (stack = lowest vert)" checked:true toolTip:"Verts with the same XY move together; only the lowest one is snapped"
	checkbox chkLoose "Single verts follow nearest stack" checked:true toolTip:"Verts alone at their XY (e.g. inner top edge) take the delta of the nearest stack instead of snapping to the ground themselves"
	checkbox chkFlat "Keep top flat (sloped ground)" checked:false toolTip:"Per building: the bottom verts follow the slope, everything above (walls, roof) moves rigidly so the roof keeps its shape and stays level"
	dropdownlist ddFlat "" items:#("Roof = highest ground + height", "Roof = keep original Z") selection:1 width:230 align:#center
	checkbox chkBoth "Also snap up (vert under a face)" checked:false
	label lblInfo "Max dist 0 = no limit" align:#left

	on chkObj changed state do
	(
		chkStack.enabled = chkLoose.enabled = chkFlat.enabled = ddFlat.enabled = not state
		chkTilt.enabled = spTilt.enabled = state
	)

	on btnSnap pressed do
		lblInfo.text = zsnapRun offset:spOffset.value both:chkBoth.checked maxDist:spMax.value keepStack:chkStack.checked followLoose:chkLoose.checked flatTop:chkFlat.checked flatMode:ddFlat.selection objSnap:chkObj.checked tilt:chkTilt.checked maxTilt:spTilt.value
)

createDialog rolZSnap style:#(#style_toolwindow, #style_sysmenu)

macroScript ZSnap category:"VersoPlace" tooltip:"Z Snap" buttonText:"Z Snap"
(
	on execute do
	(
		try (destroyDialog ::rolZSnap) catch ()
		createDialog ::rolZSnap style:#(#style_toolwindow, #style_sysmenu)
	)
)
