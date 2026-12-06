using System.Linq;
using System.Numerics;
using System.Threading;
using System.Threading.Tasks;
using Content.Shared.Atmos;
using Content.Shared.Maps;
using Robust.Client.Placement;
using Robust.Shared.Enums;
using Robust.Shared.Map;
using Robust.Shared.Map.Components;
using Robust.Shared.Prototypes;

namespace Content.GmBridge;

public sealed partial class GmBridgeSystem
{
    [Dependency] private readonly ITileDefinitionManager _tileDefinitions = default!;
    [Dependency] private readonly IPlacementManager _placement = default!;

    private object ReadMap(GmRequest request)
    {
        var bounds = GmBatch.Bounds(request);
        var uid = Resolve(request.Required("grid"));
        if (!TryComp<MapGridComponent>(uid, out var grid) || (MetaData(uid).Flags & MetaDataFlags.Detached) != 0)
            throw new ArgumentException("grid must be a currently transmitted MapGrid.");
        var maps = EntityManager.System<SharedMapSystem>();
        var transforms = EntityManager.System<SharedTransformSystem>();
        var transform = Transform(uid);
        var origin = transforms.GetWorldPosition(uid);
        var inverse = transforms.GetInvWorldMatrix(uid);
        var tiles = new List<object>();
        for (var dy = 0; dy <= (long)bounds.MaxY - bounds.MinY; dy++)
        for (var dx = 0; dx <= (long)bounds.MaxX - bounds.MinX; dx++)
        {
            var x = bounds.MinX + dx;
            var y = bounds.MinY + dy;
            var tile = maps.GetTileRef(uid, grid, new Vector2i(x, y)).Tile;
            if (_tileDefinitions[tile.TypeId] is not ContentTileDefinition definition)
                throw new InvalidOperationException("The transmitted tile has no content atmosphere definition.");
            tiles.Add(new { x, y, id = definition.ID, typeId = tile.TypeId, space = definition.MapAtmosphere });
        }

        var entities = new List<object>();
        var query = EntityQueryEnumerator<MetaDataComponent, TransformComponent>();
        while (query.MoveNext(out var entity, out var metadata, out var entityTransform))
        {
            if (entity == uid || entityTransform.GridUid != uid || GetNetEntity(entity).IsClientSide() ||
                (metadata.Flags & MetaDataFlags.Detached) != 0) continue;
            var point = Vector2.Transform(transforms.GetWorldPosition(entity), inverse);
            if (point.X < (double)bounds.MinX * grid.TileSize || point.X >= ((double)bounds.MaxX + 1) * grid.TileSize ||
                point.Y < (double)bounds.MinY * grid.TileSize || point.Y >= ((double)bounds.MaxY + 1) * grid.TileSize) continue;
            entities.Add(new { entity = GetNetEntity(entity).ToString(), prototype = metadata.EntityPrototype?.ID,
                x = point.X, y = point.Y, anchored = entityTransform.Anchored,
                components = AllComps(entity).Select(c => c.GetType().Name).Order().ToArray() });
        }
        return new
        {
            grid = GetNetEntity(uid).ToString(), map = transform.MapUid is { } map ? GetNetEntity(map).ToString() : null,
            mapId = transform.MapID.ToString(), rotation = transforms.GetWorldRotation(uid).Theta,
            worldX = origin.X, worldY = origin.Y, tileSize = grid.TileSize,
            source = "client-transmitted", tiles, entities,
            gas = new { oxygenIndex = (int)Gas.Oxygen, nitrogenIndex = (int)Gas.Nitrogen,
                slots = Atmospherics.AdjustedNumberOfGases, cellVolume = Atmospherics.CellVolume, gasConstant = Atmospherics.R },
        };
    }

    private async Task<object?> Place(GmRequest request, CancellationToken cancellation)
    {
        var batch = GmBatch.Placement(request);
        var token = request.Required("session");
        CheckBatchContext(token, cancellation);
        if (!_admin.CanAdminPlace()) GmNative.Deny("The current account cannot use native admin placement.");
        var parent = Resolve(batch.Parent);
        if (GetNetEntity(parent).IsClientSide() || (MetaData(parent).Flags & MetaDataFlags.Detached) != 0 ||
            !HasComp<MapGridComponent>(parent) && !HasComp<MapComponent>(parent))
            throw new ArgumentException("parent must be a transmitted server map entity or MapGrid.");
        if (_players.LocalEntity is not { } actor || Transform(actor).MapUid != Transform(parent).MapUid)
            throw new ArgumentException("The attached GM and placement parent must be on the same map.");
        var direction = Direction.South;
        if (batch.Direction != null && (!Enum.TryParse(batch.Direction, true, out direction) ||
            !Enum.IsDefined(direction) || direction == Direction.Invalid))
            throw new ArgumentException("direction must name a native compass direction, for example South or East.");
        if (batch.Tile != null && direction is not (Direction.South or Direction.East or Direction.North or Direction.West))
            throw new ArgumentException("Tile direction must be a cardinal direction.");
        var information = new PlacementInformation { IsTile = batch.Tile != null, MobUid = actor };
        if (batch.Tile != null)
        {
            if (!_tileDefinitions.TryGetDefinition(batch.Tile, out var tile)) throw new ArgumentException("Unknown tile definition.");
            information.TileType = tile.TileId;
            information.PlacementOption = "AlignTileAny";
        }
        else
        {
            if (!_prototypes.TryIndex<EntityPrototype>(batch.Prototype!, out var prototype)) throw new ArgumentException("Unknown entity prototype.");
            information.EntityType = prototype.ID;
            information.PlacementOption = prototype.PlacementMode;
        }
        if (_placement is not PlacementManager native) throw new InvalidOperationException("Native placement manager is unavailable.");
        var coordinates = batch.Positions.Select(p => new EntityCoordinates(parent, new Vector2(p.X, p.Y))).ToArray();
        var maps = EntityManager.System<SharedMapSystem>();
        var cells = Array.Empty<GmCell>();
        var stages = new[] { Enumerable.Range(0, coordinates.Length).ToArray() };
        if (batch.Tile != null)
        {
            if (TryComp<MapGridComponent>(parent, out var grid))
            {
                cells = batch.Positions.Select(p => GmTileStages.Cell(p, grid.TileSize)).ToArray();
                stages = GmTileStages.Plan(cells, c => maps.GetTileRef(parent, grid, new Vector2i(c.X, c.Y)).Tile.TypeId != 0,
                    information.TileType == 0);
            }
            else if (coordinates.Length != 1)
                throw new ArgumentException("A map parent permits one seed tile. Observe its new grid before placing more tiles.");
        }
        var previousReplacement = _placement.Replacement;
        var previousDirection = _placement.Direction;
        var previousMirrored = _placement.Mirrored;
        try
        {
            var mode = BeginMode();
            foreach (var point in coordinates)
            {
                SelectPoint(mode, point);
                if (!mode.IsValidPosition(point) || !mode.RangeCheck(point))
                    throw new ArgumentException("A requested position is rejected by the native placement mode or range check.");
            }
            _placement.Clear();
            var deadline = GmHost.Now + 20;
            for (var stageIndex = 0; stageIndex < stages.Length; stageIndex++)
            {
                CheckBatchContext(token, cancellation);
                if (!_admin.CanAdminPlace()) GmNative.Deny("Native placement permission changed during the batch.");
                mode = BeginMode();
                try
                {
                    foreach (var index in stages[stageIndex])
                    {
                        CheckBatchContext(token, cancellation);
                        var point = coordinates[index];
                        SelectPoint(mode, point);
                        if (!mode.IsValidPosition(point) || !mode.RangeCheck(point))
                            throw new InvalidOperationException("Native placement validity changed during the batch.");
                        request.Effect.Mark();
                        native.HandlePlacement();
                    }
                }
                finally { _placement.Clear(); }

                // Command-group messages are reliable UNORDERED and independently thread-pooled.
                // Never send dependent floor cells until prior native effects are transmitted back.
                if (stageIndex == stages.Length - 1) continue;
                while (true)
                {
                    CheckBatchContext(token, cancellation);
                    if (!_admin.CanAdminPlace()) GmNative.Deny("Native placement permission changed while awaiting tiles.");
                    if (!TryComp<MapGridComponent>(parent, out var currentGrid) || (MetaData(parent).Flags & MetaDataFlags.Detached) != 0)
                        throw new InvalidOperationException("Selected grid disappeared while awaiting native tile changes.");
                    if (stages[stageIndex].All(i => maps.GetTileRef(parent, currentGrid, new Vector2i(cells[i].X, cells[i].Y)).Tile.TypeId == information.TileType))
                        break;
                    if (GmHost.Now >= deadline) throw new InvalidOperationException("Native tile dependency did not read back before its deadline. Reconcile the partial operation; do not retry automatically.");
                    await Task.Delay(10, cancellation);
                }
            }

            PlacementMode BeginMode()
            {
                _placement.BeginPlacing(information);
                if (!_placement.IsActive || _placement.CurrentMode is not { } currentMode)
                    throw new InvalidOperationException("Native placement mode did not activate.");
                native.PlacementType = PlacementManager.PlacementTypes.None;
                _placement.Direction = direction;
                _placement.Mirrored = false;
                _placement.Replacement = false;
                return currentMode;
            }

            static void SelectPoint(PlacementMode currentMode, EntityCoordinates point)
            {
                currentMode.MouseCoords = point;
                currentMode.CurrentTile = currentMode.GetTileRef(point);
            }
        }
        finally
        {
            _placement.Clear();
            _placement.Replacement = previousReplacement;
            _placement.Direction = previousDirection;
            _placement.Mirrored = previousMirrored;
        }
        return new { dispatched = true, count = coordinates.Length, stages = stages.Length, parent = batch.Parent,
            verify = "Read transmitted tiles/entities. Native placement may skip unchanged/pending tiles and has no server completion receipt." };
    }
}
