from pathlib import Path

import folium
import geopandas as gpd
import streamlit as st
from folium.plugins import Draw, MeasureControl
from shapely.geometry import shape
from streamlit_folium import st_folium

st.set_page_config(page_title="North River Boundary Selector", layout="wide")

BASE_DIR = Path(__file__).resolve().parent
DISPLAY_CRS = "EPSG:4326"      # Folium requires geographic coordinates
PROJECTED_CRS = "EPSG:26971"   # NAD83 / Illinois East (State Plane)
SELECTION_COLUMN = "north_river_boundary"


@st.cache_data
def load_layers() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame, gpd.GeoDataFrame, gpd.GeoDataFrame, gpd.GeoDataFrame]:
    blocks_disp = gpd.read_file(BASE_DIR / "blocks_in_elem.geojson").to_crs(DISPLAY_CRS)
    elem_disp = gpd.read_file(BASE_DIR / "elem_in_1mibuffer.geojson").to_crs(DISPLAY_CRS)
    blocks_proj = blocks_disp.to_crs(PROJECTED_CRS)
    elem_proj = elem_disp.to_crs(PROJECTED_CRS)
    north_river = gpd.read_file(BASE_DIR / "north_river.geojson").to_crs(DISPLAY_CRS)
    return blocks_disp, elem_disp, blocks_proj, elem_proj, north_river


def build_export_gdf(blocks: gpd.GeoDataFrame, selected_blocks: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    export_gdf = blocks.copy()
    export_gdf[SELECTION_COLUMN] = 0
    if not selected_blocks.empty:
        export_gdf.loc[selected_blocks.index, SELECTION_COLUMN] = 1
    return export_gdf


blocks_in_elem, elem_in_1mibuffer, blocks_proj, elem_proj, north_river = load_layers()

st.title("North River Boundary Selector")
st.write("Draw a rectangle or polygon on the map to flag selected census blocks.")

# centroid derived from display-CRS layer (lon/lat)
map_center = [
    float(blocks_in_elem.geometry.centroid.y.mean()),
    float(blocks_in_elem.geometry.centroid.x.mean()),
]

folium_map = folium.Map(location=map_center, zoom_start=12, tiles="CartoDB positron", control_scale=True)

folium.GeoJson(
    elem_in_1mibuffer,
    name="Elementary boundaries",
    style_function=lambda _: {
        "color": "#7c3aed",
        "fillColor": "#7c3aed",
        "fillOpacity": 0.08,
        "weight": 2,
    },
    tooltip=folium.GeoJsonTooltip(fields=[column for column in ["short_name_left"] if column in elem_in_1mibuffer.columns]),
).add_to(folium_map)

folium.GeoJson(
    blocks_in_elem,
    name="Census blocks",
    style_function=lambda _: {
        "color": "#475569",
        "fillColor": "#94a3b8",
        "fillOpacity": 0.2,
        "weight": 1,
    },
).add_to(folium_map)

folium.GeoJson(
    north_river,
    name="North River school",
    marker=folium.CircleMarker(radius=8, color="#dc2626", fill=True, fill_color="#dc2626", fill_opacity=0.9),
    tooltip=folium.GeoJsonTooltip(fields=["short_name", "address"]),
).add_to(folium_map)

Draw(
    export=False,
    draw_options={
        "polyline": False,
        "circle": False,
        "circlemarker": False,
        "marker": False,
    },
).add_to(folium_map)

MeasureControl(
    position="topleft",
    primary_length_unit="miles",
    secondary_length_unit="kilometers",
).add_to(folium_map)

folium.LayerControl().add_to(folium_map)

map_state = st_folium(
    folium_map,
    width=1100,
    height=650,
    returned_objects=["last_active_drawing"],
)

selected_blocks = gpd.GeoDataFrame(columns=blocks_proj.columns, crs=PROJECTED_CRS)

feature = map_state.get("last_active_drawing") if map_state else None
if feature and feature.get("geometry"):
    # Drawn geometry arrives in EPSG:4326; reproject to State Plane for accurate query
    drawn_gdf = gpd.GeoDataFrame(geometry=[shape(feature["geometry"])], crs=DISPLAY_CRS)
    selection_geom_proj = drawn_gdf.to_crs(PROJECTED_CRS).geometry.iloc[0]
    selected_blocks = blocks_proj[blocks_proj.centroid.within(selection_geom_proj)].copy()

# Export uses display-CRS layer for GeoJSON compatibility
export_gdf = build_export_gdf(blocks_in_elem, selected_blocks)

metric_col1, metric_col2, metric_col3 = st.columns(3)
metric_col1.metric("Selected blocks", int(export_gdf[SELECTION_COLUMN].sum()))
#metric_col2.metric(
#    "Total population",
#    int(selected_blocks["total_pop"].fillna(0).astype(float).sum()) if "total_pop" in selected_blocks.columns else 0,
#)
metric_col3.metric(
    "Age 0-14",
    int(selected_blocks["age_0_14"].fillna(0).astype(float).sum()) if "age_0_14" in selected_blocks.columns else 0,
)

if selected_blocks.empty:
    st.info("No blocks selected yet. Draw a rectangle or polygon on the map.")
else:
    selected_columns = [
        column
        for column in ["GEOID20", "total_pop", "age_0_14", "short_name_left"]
        if column in selected_blocks.columns
    ]
    st.subheader("Selected blocks preview")
    st.dataframe(selected_blocks[selected_columns].drop_duplicates(), use_container_width=True)

csv_bytes = export_gdf.drop(columns="geometry", errors="ignore").to_csv(index=False).encode("utf-8")
geojson_bytes = export_gdf.to_json().encode("utf-8")

button_col1, button_col2 = st.columns(2)
button_col1.download_button(
    label="Download flagged CSV",
    data=csv_bytes,
    file_name="blocks_in_elem_selected.csv",
    mime="text/csv",
)
button_col2.download_button(
    label="Download flagged GeoJSON",
    data=geojson_bytes,
    file_name="blocks_in_elem_selected.geojson",
    mime="application/geo+json",
)

st.subheader("Flagged dataset preview")
st.dataframe(
    export_gdf.drop(columns="geometry", errors="ignore")[[column for column in ["GEOID20", SELECTION_COLUMN, "total_pop", "age_0_14"] if column in export_gdf.columns]],
    use_container_width=True,
)
