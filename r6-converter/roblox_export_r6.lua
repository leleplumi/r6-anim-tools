-- Roblox Studio Command Bar Script: Exporta UMA ou VÁRIAS animações R6 por ID ou Seleção!
-- Como usar no Roblox Studio:
--   1. Preencha a tabela `ANIMATIONS` abaixo com { name = "nome_no_horizon", id = "rbxassetid://123456789" } (ou só o número).
--      (Se deixar a tabela vazia, ele exporta a KeyframeSequence selecionada no Explorer.)
--   2. Cole e execute na Command Bar do Roblox Studio (View -> Command Bar).
--   3. Copie tudo entre === BEGIN R6 BATCH JSON === e === END R6 BATCH JSON === no Output,
--      salve como `export.json` e rode:
--      python tools/r6-converter/convert_r6.py export.json --out-dir animations

local ANIMATIONS = {
    { name = "walk_fwd",   id = "rbxassetid://89964074215967" },
    { name = "walk_bwd",   id = "rbxassetid://130998153408337" },
    { name = "walk_left",  id = "rbxassetid://74572124066909" },
    { name = "walk_right", id = "rbxassetid://89794124207313" },

    { name = "run_fwd",    id = "rbxassetid://129315272818086" },
    { name = "run_bwd",    id = "rbxassetid://73386519932772" },
    { name = "run_left",   id = "rbxassetid://76993637916091" },
    { name = "run_right",  id = "rbxassetid://137565827426161" },
}

local Selection = game:GetService("Selection")
local HttpService = game:GetService("HttpService")
local KeyframeSequenceProvider = game:GetService("KeyframeSequenceProvider")

local R6_PARTS = {
    "HumanoidRootPart",
    "Torso",
    "Head",
    "Left Arm",
    "Right Arm",
    "Left Leg",
    "Right Leg",
}

local function normalizeAssetId(rawId)
    local s = tostring(rawId):gsub("%s+", "")
    local digits = s:match("(%d+)$")
    if digits then
        return "rbxassetid://" .. digits, digits
    end
    return s, s
end

local function cframeToTable(cf)
    local x, y, z, r00, r01, r02, r10, r11, r12, r20, r21, r22 = cf:GetComponents()
    return {
        pos = {x, y, z},
        mat = {
            r00, r01, r02,
            r10, r11, r12,
            r20, r21, r22,
        }
    }
end

local function serializeKeyframeSequence(seq, customName, assetId)
    local keyframes = {}
    for _, kf in ipairs(seq:GetKeyframes()) do
        local poses = {}
        local function collectPoses(parent)
            for _, child in ipairs(parent:GetChildren()) do
                if child:IsA("Pose") then
                    if table.find(R6_PARTS, child.Name) then
                        poses[child.Name] = {
                            cframe = cframeToTable(child.CFrame),
                            easing_style = child.EasingStyle.Name,
                            easing_direction = child.EasingDirection.Name,
                            weight = child.Weight,
                        }
                    end
                    collectPoses(child)
                end
            end
        end
        collectPoses(kf)
        table.insert(keyframes, {
            time = kf.Time,
            name = kf.Name,
            poses = poses,
        })
    end
    table.sort(keyframes, function(a, b) return a.time < b.time end)

    return {
        name = (customName and customName ~= "") and customName or seq.Name,
        asset_id = assetId or "",
        loop = seq.Loop,
        priority = seq.Priority.Name,
        keyframes = keyframes,
    }
end

local function loadSequenceById(assetUrl)
    local ok, seq = pcall(function()
        return KeyframeSequenceProvider:GetKeyframeSequenceAsync(assetUrl)
    end)
    if ok and seq and seq:IsA("KeyframeSequence") then
        return seq
    end
    -- Fallback via game:GetObjects (útil no Studio para assets locais/publicados)
    local ok2, objs = pcall(function()
        return game:GetObjects(assetUrl)
    end)
    if ok2 and objs then
        for _, obj in ipairs(objs) do
            if obj:IsA("KeyframeSequence") then
                return obj
            end
            local nested = obj:FindFirstChildWhichIsA("KeyframeSequence", true)
            if nested then
                return nested
            end
        end
    end
    return nil
end

local exported = {}

if #ANIMATIONS > 0 then
    for i, entry in ipairs(ANIMATIONS) do
        local url, numericId = normalizeAssetId(entry.id)
        local seq = loadSequenceById(url)
        if not seq then
            warn(string.format("[R6 Exporter] (%d/%d) Falha ao carregar '%s' (%s). Verifique permissão/ID.", i, #ANIMATIONS, tostring(entry.name), url))
        else
            local item = serializeKeyframeSequence(seq, entry.name, numericId)
            if entry.loop ~= nil then
                item.loop = entry.loop
            end
            table.insert(exported, item)
            print(string.format("[R6 Exporter] (%d/%d) OK: %s (ID %s, %d keyframes)", i, #ANIMATIONS, item.name, numericId, #item.keyframes))
        end
    end
else
    for _, obj in ipairs(Selection:Get()) do
        if obj:IsA("KeyframeSequence") then
            table.insert(exported, serializeKeyframeSequence(obj, obj.Name, ""))
        else
            for _, child in ipairs(obj:GetDescendants()) do
                if child:IsA("KeyframeSequence") then
                    table.insert(exported, serializeKeyframeSequence(child, child.Name, ""))
                end
            end
        end
    end
end

if #exported == 0 then
    warn("[R6 Exporter] Nenhuma animação exportada! Preencha `ANIMATIONS` no topo do script ou selecione uma KeyframeSequence no Explorer.")
    return
end

local payload = {
    format = "roblox_r6_batch_v1",
    count = #exported,
    animations = exported,
}

local json = HttpService:JSONEncode(payload)

-- Também salva em um Folder no Workspace para copiar sem limite de Output caso seja grande
pcall(function()
    local old = workspace:FindFirstChild("_R6Export")
    if old then old:Destroy() end
    local folder = Instance.new("Folder")
    folder.Name = "_R6Export"
    folder.Parent = workspace
    local chunkSize = 100000
    local idx = 1
    for s = 1, #json, chunkSize do
        local sv = Instance.new("StringValue")
        sv.Name = "Part_" .. idx
        sv.Value = string.sub(json, s, s + chunkSize - 1)
        sv.Parent = folder
        idx += 1
    end
end)

-- Imprime em blocos de 4000 chars para evitar truncamento no Output do Roblox Studio
print("=== BEGIN R6 BATCH JSON ===")
local printChunk = 4000
for s = 1, #json, printChunk do
    print(string.sub(json, s, s + printChunk - 1))
end
print("=== END R6 BATCH JSON ===")
print(string.format("[R6 Exporter] Concluído! %d animações (%d bytes). Copie do Output ou de workspace._R6Export.", #exported, #json))
